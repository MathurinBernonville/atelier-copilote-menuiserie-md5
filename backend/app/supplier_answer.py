import re
import sqlite3
from datetime import date
from enum import StrEnum

from pydantic import BaseModel

from app.chiffrage import _accord_valide as is_valid_agreement
from app.extraction import norm
from app.graph_paths import Direction, Step, load_start_step, neighbour_steps
from app.graph_schema import NodeType, Relation

SUPPLIER_QUESTION = re.compile(r"\bfourni\w*|\baccords?\b|\bremises?\b")
EXPIRING_SOON_DAYS = 30
AGREEMENTS_SOURCE = "onglet Accords_Fournisseurs du référentiel"


class AgreementStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    INACTIVE = "inactive"
    NONE = "none"


class SupplierItem(BaseModel):
    supplier: str
    product_ref: str | None
    product_label: str | None
    agreement_status: AgreementStatus
    discount_pct: float | None
    end_date: str | None
    days_left: int | None
    expiring_soon: bool
    path: list[str]
    source: str
    short_answer: str


def is_supplier_question(question: str) -> bool:
    return SUPPLIER_QUESTION.search(norm(question)) is not None


def agreement_status(props: dict, today: date) -> AgreementStatus:
    pricing_view = {"accord_actif": props["actif"], "date_fin_accord": props["fin"], "remise_pct": props["remise_pct"]}
    if is_valid_agreement(pricing_view, today):
        return AgreementStatus.ACTIVE
    if props["fin"] and date.fromisoformat(props["fin"]) < today:
        return AgreementStatus.EXPIRED
    return AgreementStatus.INACTIVE


def related_step(con: sqlite3.Connection, node_id: str, relation: Relation) -> Step | None:
    return next((s for s in neighbour_steps(con, node_id, Direction.OUTGOING) if s.relation == relation), None)


def format_day(iso_date: str) -> str:
    return date.fromisoformat(iso_date).strftime("%d/%m/%Y")


def format_pct(value: float) -> str:
    return f"{value:g}".replace(".", ",") + " %"


def plural_days(days: int) -> str:
    return f"{days} jour" + ("s" if days > 1 else "")


def describe_agreement(status: AgreementStatus, discount_pct: float | None, end_date: str | None,
                       days_left: int | None, expiring_soon: bool) -> str:
    if status == AgreementStatus.ACTIVE:
        sentence = (f"accord actif, remise de {format_pct(discount_pct)} jusqu'au {format_day(end_date)} "
                    f"(dans {plural_days(days_left)}).")
        return sentence + (" À renouveler bientôt." if expiring_soon else "")
    if status == AgreementStatus.EXPIRED:
        return f"accord expiré depuis le {format_day(end_date)}, aucune remise."
    if status == AgreementStatus.INACTIVE:
        return "accord inactif, aucune remise."
    return "pas d'accord fournisseur, aucune remise."


def build_supplier_item(con: sqlite3.Connection, supplier: Step, product: Step | None, today: date) -> SupplierItem:
    agreement = related_step(con, supplier.node_id, Relation.HAS_AGREEMENT)
    props = agreement.node_props if agreement else {}
    status = agreement_status(props, today) if agreement else AgreementStatus.NONE
    end_date = props.get("fin")
    days_left = (date.fromisoformat(end_date) - today).days if end_date else None
    expiring_soon = status == AgreementStatus.ACTIVE and days_left <= EXPIRING_SOON_DAYS
    subject = f"{product.label} : fournisseur {supplier.label}, " if product else f"{supplier.label} : "
    agreement_text = describe_agreement(status, props.get("remise_pct"), end_date, days_left, expiring_soon)
    return SupplierItem(
        supplier=supplier.label,
        product_ref=product.node_id if product else None,
        product_label=product.label if product else None,
        agreement_status=status,
        discount_pct=props.get("remise_pct"),
        end_date=end_date,
        days_left=days_left,
        expiring_soon=expiring_soon,
        path=([product.node_id] if product else []) + [supplier.node_id] + ([agreement.node_id] if agreement else []),
        source=AGREEMENTS_SOURCE,
        short_answer=subject + agreement_text,
    )


def suppliers_of_products(con: sqlite3.Connection, product_refs: list[str], today: date) -> list[SupplierItem]:
    items = []
    for ref in product_refs:
        product = load_start_step(con, ref)
        supplier = related_step(con, ref, Relation.SUPPLIED_BY)
        if supplier:
            items.append(build_supplier_item(con, supplier, product, today))
    return items


def suppliers_by_id(con: sqlite3.Connection, supplier_ids: list[str], today: date) -> list[SupplierItem]:
    return [build_supplier_item(con, load_start_step(con, sid), None, today) for sid in supplier_ids]


def all_suppliers(con: sqlite3.Connection, today: date) -> list[SupplierItem]:
    ids = [r[0] for r in con.execute("SELECT id FROM graph_nodes WHERE type = ? ORDER BY rowid",
                                     (NodeType.SUPPLIER,))]
    return suppliers_by_id(con, ids, today)


def answer_suppliers(con: sqlite3.Connection, product_refs: list[str], supplier_ids: list[str],
                     today: date) -> list[SupplierItem]:
    if product_refs:
        return suppliers_of_products(con, product_refs, today)
    if supplier_ids:
        return suppliers_by_id(con, supplier_ids, today)
    return all_suppliers(con, today)


def describe_supplier_details(items: list[SupplierItem]) -> str:
    lines = [f"{' → '.join(i.path)} : {i.short_answer}" for i in items]
    return "\n".join(lines + [f"Source : {AGREEMENTS_SOURCE}."])
