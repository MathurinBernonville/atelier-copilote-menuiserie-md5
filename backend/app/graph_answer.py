import sqlite3
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from pydantic import BaseModel

from app.graph_paths import Direction, UnknownNodeError, find_paths
from app.llm_understanding import ChatSender, LlmSettings, UnderstandingMode, understand_question
from app.question_entities import DEFAULT_OUT_OF_CATALOGUE_REASON, Entities
from app.rules import Decision, decider_tva, famille
from app.supplier_answer import SupplierItem, answer_suppliers, describe_supplier_details, is_supplier_question


class VatCheck(StrEnum):
    MATCH = "match"
    MISMATCH = "mismatch"
    MISSING = "missing"


class AnswerStatus(StrEnum):
    CONFIRMED = "confirmed"
    TO_CHECK = "to_check"


QUOTE_STATUS_LABELS = {
    "signe": "signé", "envoye": "envoyé", "en_attente": "en attente", "relance": "relancé",
    "a_refaire": "à refaire", "perdu": "perdu", "a_chiffrer": "à chiffrer", "inconnu": "statut inconnu",
}


class AnswerItem(BaseModel):
    client: str | None
    quote_id: str | None
    quote_status: str | None
    product_ref: str
    product_label: str
    vat_rate_pct: float
    rule: str
    rule_source: str
    explanation: str
    to_check: list[str]
    status: AnswerStatus
    announced_vat_pct: float | None
    vat_check: VatCheck | None
    path: list[str]
    short_answer: str


class OutOfCatalogueItem(BaseModel):
    quote_id: str | None
    label: str
    reason: str


class SkippedQuote(BaseModel):
    client: str
    quote_id: str
    status: str
    announced_vat_pct: float | None


class Answer(BaseModel):
    question: str
    understood: bool
    understanding: UnderstandingMode
    short_answer: str
    answer: str
    items: list[AnswerItem]
    out_of_catalogue: list[OutOfCatalogueItem]
    skipped_quotes: list[SkippedQuote]
    suppliers: list[SupplierItem] = []
    notes: list[str]


@dataclass
class QuoteContext:
    client_id: str
    client_label: str
    quote_id: str
    status: str
    announced_vat_pct: float | None
    products: dict[str, list[str]] = field(default_factory=dict)
    out_of_catalogue: list[str] = field(default_factory=list)


@dataclass
class Knowledge:
    catalogue: dict[str, dict]
    rules: dict[str, dict]


def vat_rate_node_id(rate: float) -> str:
    return f"TVA-{rate}"


def format_rate(rate: float) -> str:
    return f"{rate:g}".replace(".", ",") + " %"


def compare_vat(announced: float | None, computed: float, has_quote: bool) -> VatCheck | None:
    if announced is None:
        return VatCheck.MISSING if has_quote else None
    return VatCheck.MATCH if announced == computed else VatCheck.MISMATCH


def load_knowledge(con: sqlite3.Connection) -> Knowledge:
    return Knowledge(catalogue={r["ref"]: dict(r) for r in con.execute("SELECT * FROM produits")},
                     rules={r["code"]: dict(r) for r in con.execute("SELECT * FROM regles")})


def ensure_nodes_exist(con: sqlite3.Connection, node_ids: list[str]) -> None:
    for node_id in node_ids:
        if con.execute("SELECT 1 FROM graph_nodes WHERE id = ?", (node_id,)).fetchone() is None:
            raise UnknownNodeError(f"Noeud cité absent du graphe : {node_id}")


def node_label(con: sqlite3.Connection, node_id: str) -> str:
    row = con.execute("SELECT label FROM graph_nodes WHERE id = ?", (node_id,)).fetchone()
    if row is None:
        raise UnknownNodeError(f"Noeud absent du graphe : {node_id}")
    return row[0]


def quotes_of_client(con: sqlite3.Connection, client_id: str) -> list[QuoteContext]:
    quotes: dict[str, QuoteContext] = {}
    for path in find_paths(con, client_id, Direction.OUTGOING, max_depth=2):
        client, quote = path[0], path[1]
        context = quotes.setdefault(quote.node_id, QuoteContext(
            client.node_id, client.label, quote.node_id, quote.node_props["status"],
            quote.node_props["announced_vat_pct"],
            out_of_catalogue=quote.node_props["out_of_catalogue"]))
        if len(path) == 3:
            context.products.setdefault(path[2].node_id, path[2].edge_props["warnings"])
    return list(quotes.values())


def keep_wanted_products(quote: QuoteContext, wanted_refs: set[str]) -> QuoteContext | None:
    if not wanted_refs:
        return quote
    kept = {ref: w for ref, w in quote.products.items() if ref in wanted_refs}
    if not kept:
        return None
    return QuoteContext(quote.client_id, quote.client_label, quote.quote_id, quote.status,
                        quote.announced_vat_pct, kept, [])


def select_quotes(quotes: list[QuoteContext],
                  entities: Entities) -> tuple[list[QuoteContext], list[QuoteContext]]:
    wanted_refs = {p.ref for p in entities.products}
    selected, set_aside_for_rate = [], []
    for quote in quotes:
        quote = keep_wanted_products(quote, wanted_refs)
        if quote is None:
            continue
        if entities.announced_vat_pct is not None and quote.announced_vat_pct != entities.announced_vat_pct:
            set_aside_for_rate.append(quote)
        else:
            selected.append(quote)
    return selected, set_aside_for_rate


NORMAL_RATE_RULE = "TVA-NEUF-AGENC-06"
RENOVATION_RATE_RULE = "TVA-RENO-STD-05"
FITTING_FAMILY = "agencement"
OLD_HOUSING = "logement de plus de 2 ans"
INSULATING = "produit assez isolant (critère RGE atteint)"
NOT_INSULATING = "produit pas assez isolant pour le taux réduit"
OLD_HOUSING_CONDITION = " si le logement a plus de 2 ans"


def normal_rate_cause(product: dict, entities: Entities) -> str:
    if famille(product["categorie"], product["designation"]) == FITTING_FAMILY:
        return "agencement sur mesure"
    if entities.professional_premises:
        return "local professionnel"
    return "logement de moins de 2 ans"


def rate_reason(decision: Decision, product: dict, entities: Entities) -> str:
    if decision.regle == NORMAL_RATE_RULE:
        return f"{normal_rate_cause(product, entities)} (taux normal)"
    insulated = decision.regle != RENOVATION_RATE_RULE
    if entities.housing_age_years is None:
        return INSULATING if insulated else NOT_INSULATING
    return f"{OLD_HOUSING} et {INSULATING}" if insulated else f"{OLD_HOUSING}, mais {NOT_INSULATING}"


def rate_condition(decision: Decision, entities: Entities) -> str:
    if decision.regle == NORMAL_RATE_RULE or entities.housing_age_years is not None:
        return ""
    return OLD_HOUSING_CONDITION


SHORT_VAT_CHECK_SENTENCE = {
    VatCheck.MATCH: "Le taux annoncé ({announced}) est le bon.",
    VatCheck.MISMATCH: "Attention : le taux annoncé ({announced}) n'est pas le bon.",
    VatCheck.MISSING: "Le devis n'indique pas de TVA.",
}
SHORT_TO_CHECK_SENTENCE = "À vérifier avant de l'annoncer (voir le détail)."


def short_item_answer(item: AnswerItem, reason: str, condition: str) -> str:
    subject = f"Devis {item.quote_id}, {item.product_label}" if item.quote_id else item.product_label
    sentences = [f"{subject} : TVA à {format_rate(item.vat_rate_pct)}{condition}, car {reason}."]
    if item.vat_check:
        announced = format_rate(item.announced_vat_pct) if item.announced_vat_pct is not None else ""
        sentences.append(SHORT_VAT_CHECK_SENTENCE[item.vat_check].format(announced=announced))
    if item.to_check:
        sentences.append(SHORT_TO_CHECK_SENTENCE)
    return " ".join(sentences)


def build_item(con: sqlite3.Connection, knowledge: Knowledge, entities: Entities, product_ref: str,
               warnings: list[str], quote: QuoteContext | None) -> AnswerItem:
    product = knowledge.catalogue[product_ref]
    decision = decider_tva(product, entities.housing_age_years, entities.professional_premises, knowledge.rules)
    path = ([quote.client_id, quote.quote_id] if quote else []) + [
        product_ref, decision.regle, vat_rate_node_id(decision.taux)]
    ensure_nodes_exist(con, path)
    to_check = list(warnings) + decision.verifications
    announced = quote.announced_vat_pct if quote else entities.announced_vat_pct
    item = AnswerItem(
        client=quote.client_label if quote else None,
        quote_id=quote.quote_id if quote else None,
        quote_status=quote.status if quote else None,
        product_ref=product_ref,
        product_label=product["designation"],
        vat_rate_pct=decision.taux,
        rule=decision.regle,
        rule_source=decision.source,
        explanation=decision.explication,
        to_check=to_check,
        status=AnswerStatus.TO_CHECK if to_check else AnswerStatus.CONFIRMED,
        announced_vat_pct=announced,
        vat_check=compare_vat(announced, decision.taux, quote is not None),
        path=path,
        short_answer="",
    )
    reason, condition = rate_reason(decision, product, entities), rate_condition(decision, entities)
    return item.model_copy(update={"short_answer": short_item_answer(item, reason, condition)})


VAT_CHECK_SENTENCE = {
    VatCheck.MATCH: "✅ Conforme à la TVA annoncée ({announced}).",
    VatCheck.MISMATCH: "⚠️ TVA annoncée {announced} : écart avec la règle.",
    VatCheck.MISSING: "TVA non renseignée sur le devis.",
}


def join_checks(checks: list[str]) -> str:
    return " ; ".join(check.rstrip(". ") for check in checks) + "."


def describe_item(item: AnswerItem) -> str:
    subject = (f"Devis {item.quote_id} ({item.client}, {QUOTE_STATUS_LABELS[item.quote_status]}) – "
               f"{item.product_label}") if item.quote_id else item.product_label
    sentence = (f"{subject} : TVA {format_rate(item.vat_rate_pct)} (règle {item.rule}, {item.rule_source}). "
                f"{item.explanation}")
    if item.vat_check:
        announced = format_rate(item.announced_vat_pct) if item.announced_vat_pct is not None else ""
        sentence += " " + VAT_CHECK_SENTENCE[item.vat_check].format(announced=announced)
    if item.to_check:
        sentence += " À vérifier : " + join_checks(item.to_check)
    return sentence


def describe_out_of_catalogue(item: OutOfCatalogueItem) -> str:
    where = f" (devis {item.quote_id})" if item.quote_id else ""
    return f"{item.label}{where} : {item.reason} Aucun taux proposé."


def describe_announced_rate(rate: float | None) -> str:
    return f"TVA annoncée {format_rate(rate)}" if rate is not None else "TVA non renseignée"


def describe_skipped_quotes(skipped: list[SkippedQuote], asked_rate: float | None) -> str:
    quotes = ", ".join(f"{q.quote_id} ({QUOTE_STATUS_LABELS[q.status]}, {describe_announced_rate(q.announced_vat_pct)})"
                       for q in skipped)
    return f"Devis non retenus car la TVA annoncée n'est pas {format_rate(asked_rate)} : {quotes}."


NOT_UNDERSTOOD = ("Je réponds seulement aux questions de TVA sur un produit, un client ou un devis, et je n'ai "
                  "reconnu ni client ni produit ici. Précisez un client (ex. : Gaudin) ou un produit "
                  "(ex. : baie coulissante alu).")


def short_out_of_catalogue_answer(item: OutOfCatalogueItem) -> str:
    if item.reason != DEFAULT_OUT_OF_CATALOGUE_REASON:
        return describe_out_of_catalogue(item)
    where = f" (devis {item.quote_id})" if item.quote_id else ""
    return f"{item.label}{where} : pas dans le catalogue de Bruno, aucun taux proposé."


def compose_short_answer(client_labels: list[str], items: list[AnswerItem],
                         out_of_catalogue: list[OutOfCatalogueItem]) -> str:
    lines = [i.short_answer for i in items] + [short_out_of_catalogue_answer(o) for o in out_of_catalogue]
    if not lines and client_labels:
        lines.append(f"Aucun devis de {', '.join(client_labels)} ne correspond à la question.")
    return "\n".join(lines)


def compose_details(items: list[AnswerItem], out_of_catalogue: list[OutOfCatalogueItem],
                    skipped: list[SkippedQuote], asked_rate: float | None, notes: list[str]) -> str:
    lines = [describe_item(i) for i in items] + [describe_out_of_catalogue(o) for o in out_of_catalogue]
    if skipped:
        lines.append(describe_skipped_quotes(skipped, asked_rate))
    return "\n".join(lines + notes)


def compose_text(short_answer: str, details: str) -> str:
    return f"{short_answer}\n\nDétails :\n{details}" if details else short_answer


def products_of_clients(con: sqlite3.Connection, client_ids: list[str]) -> list[str]:
    refs = [ref for client_id in client_ids for quote in quotes_of_client(con, client_id) for ref in quote.products]
    return list(dict.fromkeys(refs))


def answer_supplier_question(con: sqlite3.Connection, question: str, entities: Entities, today: date,
                             understanding_mode: UnderstandingMode, notes: list[str]) -> Answer:
    product_refs = [p.ref for p in entities.products] or products_of_clients(con, entities.client_ids)
    suppliers = answer_suppliers(con, product_refs, entities.supplier_ids, today)
    for item in suppliers:
        ensure_nodes_exist(con, item.path)
    short_answer = "\n".join(item.short_answer for item in suppliers)
    return Answer(question=question, understood=True, understanding=understanding_mode, short_answer=short_answer,
                  answer=compose_text(short_answer, "\n".join([describe_supplier_details(suppliers)] + notes)),
                  items=[], out_of_catalogue=[], skipped_quotes=[], suppliers=suppliers, notes=notes)


def answer_question(con: sqlite3.Connection, question: str, today: date, settings: LlmSettings | None = None,
                    send: ChatSender | None = None) -> Answer:
    understanding = understand_question(con, question, today, settings, send)
    entities = understanding.entities
    if is_supplier_question(question):
        return answer_supplier_question(con, question, entities, today, understanding.mode, understanding.notes)
    understood = bool(entities.client_ids or entities.products or entities.out_of_catalogue)
    if not understood:
        return Answer(question=question, understood=False, understanding=understanding.mode,
                      short_answer=NOT_UNDERSTOOD, answer="\n".join([NOT_UNDERSTOOD] + understanding.notes), items=[], out_of_catalogue=[],
                      skipped_quotes=[], notes=understanding.notes)

    knowledge = load_knowledge(con)
    items: list[AnswerItem] = []
    out_of_catalogue: list[OutOfCatalogueItem] = []
    skipped: list[SkippedQuote] = []
    client_labels: list[str] = []
    if entities.client_ids:
        for client_id in entities.client_ids:
            quotes, set_aside = select_quotes(quotes_of_client(con, client_id), entities)
            client_labels.append(node_label(con, client_id))
            skipped += [SkippedQuote(client=q.client_label, quote_id=q.quote_id, status=q.status,
                                     announced_vat_pct=q.announced_vat_pct) for q in set_aside]
            for quote in quotes:
                items += [build_item(con, knowledge, entities, ref, warnings, quote)
                          for ref, warnings in quote.products.items()]
                out_of_catalogue += [OutOfCatalogueItem(quote_id=quote.quote_id, label=label,
                                                        reason=DEFAULT_OUT_OF_CATALOGUE_REASON)
                                     for label in quote.out_of_catalogue]
    else:
        items = [build_item(con, knowledge, entities, p.ref, p.warnings, None) for p in entities.products]
        out_of_catalogue = [OutOfCatalogueItem(quote_id=None, label=m.label, reason=m.reason)
                            for m in entities.out_of_catalogue]

    short_answer = compose_short_answer(client_labels, items, out_of_catalogue)
    details = compose_details(items, out_of_catalogue, skipped, entities.announced_vat_pct, understanding.notes)
    return Answer(question=question, understood=True, understanding=understanding.mode,
                  short_answer=short_answer, answer=compose_text(short_answer, details),
                  items=items, out_of_catalogue=out_of_catalogue, skipped_quotes=skipped, notes=understanding.notes)
