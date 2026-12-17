import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from app.extraction import norm, reconnaitre
from app.graph_schema import NodeType


@dataclass
class ProductMention:
    ref: str
    match_level: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class OutOfCatalogueMention:
    label: str
    reason: str


@dataclass
class Entities:
    client_ids: list[str] = field(default_factory=list)
    products: list[ProductMention] = field(default_factory=list)
    out_of_catalogue: list[OutOfCatalogueMention] = field(default_factory=list)
    supplier_ids: list[str] = field(default_factory=list)
    housing_age_years: float | None = None
    announced_vat_pct: float | None = None
    professional_premises: bool = False


NAME_STOPWORDS = {"m", "mme", "mr", "et", "de", "du", "la", "le", "les", "des", "copro", "sci"}
SEGMENT_SEPARATOR = re.compile(r",|;|\bet\b")
YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
AGE_IN_YEARS = re.compile(r"\b(\d{1,3})\s*ans?\b")
ANNOUNCED_RATE = re.compile(r"(\d{1,2}(?:[.,]\d)?)\s*%")
PROFESSIONAL = re.compile(r"\blocal\s+(?:commercial|pro\w*)|\bbureaux?\b|\bcommerce\b")
SHUTTER = re.compile(r"\bvolets?\b")
SHUTTER_TYPE_GIVEN = re.compile(r"\broulants?\b|\bvr\b|\bbattants?\b|\bbois\b")
ROLLING_SHUTTER_ASSUMED = ("« volet » lu comme volet roulant : les volets battants ne sont pas au référentiel, "
                           "à confirmer.")
DEFAULT_OUT_OF_CATALOGUE_REASON = "Absent du référentiel."


def contains_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text) is not None


def name_keywords(name: str) -> list[str]:
    return [w for w in re.findall(r"[\w-]+", norm(name)) if w not in NAME_STOPWORDS and len(w) >= 3]


def nodes_of_type(con: sqlite3.Connection, node_type: NodeType) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in con.execute("SELECT id, label FROM graph_nodes WHERE type = ? ORDER BY id",
                                              (node_type,))]


def detect_clients(con: sqlite3.Connection, text: str) -> list[str]:
    return [node_id for node_id, label in nodes_of_type(con, NodeType.CLIENT)
            if any(contains_word(text, kw) for kw in name_keywords(label))]


def detect_suppliers(con: sqlite3.Connection, text: str) -> list[str]:
    return [node_id for node_id, label in nodes_of_type(con, NodeType.SUPPLIER)
            if any(contains_word(text, norm(part).split()[0]) for part in label.split("/"))]


def is_shutter_without_type(segment: str) -> bool:
    text = norm(segment)
    return SHUTTER.search(text) is not None and SHUTTER_TYPE_GIVEN.search(text) is None


def match_segment(segment: str, catalogue: dict) -> tuple[dict | None, list[str]]:
    if is_shutter_without_type(segment):
        return reconnaitre(SHUTTER.sub("volet roulant", norm(segment)), catalogue), [ROLLING_SHUTTER_ASSUMED]
    return reconnaitre(segment, catalogue), []


def detect_products(con: sqlite3.Connection,
                    question: str) -> tuple[list[ProductMention], list[OutOfCatalogueMention]]:
    catalogue = {r["ref"]: dict(r) for r in con.execute("SELECT * FROM produits")}
    products: list[ProductMention] = []
    out_of_catalogue: list[OutOfCatalogueMention] = []
    for segment in SEGMENT_SEPARATOR.split(question):
        match, extra_warnings = match_segment(segment, catalogue)
        if match is None:
            continue
        if match["produit"] is None:
            reason = match["alertes"][0] if match["alertes"] else DEFAULT_OUT_OF_CATALOGUE_REASON
            out_of_catalogue.append(OutOfCatalogueMention(match["libelle"], reason))
        elif match["produit"] not in [p.ref for p in products]:
            products.append(ProductMention(match["produit"], match["niveau"], match["alertes"] + extra_warnings))
    return products, out_of_catalogue


def detect_housing_age(text: str, today: date) -> float | None:
    years = [int(y) for y in YEAR.findall(text) if int(y) <= today.year]
    if years:
        return today.year - years[0]
    age = AGE_IN_YEARS.search(text)
    return int(age.group(1)) if age else None


def detect_announced_rate(text: str) -> float | None:
    rate = ANNOUNCED_RATE.search(text)
    return float(rate.group(1).replace(",", ".")) if rate else None


def detect_entities(con: sqlite3.Connection, question: str, today: date) -> Entities:
    text = norm(question)
    products, out_of_catalogue = detect_products(con, question)
    return Entities(
        client_ids=detect_clients(con, text),
        products=products,
        out_of_catalogue=out_of_catalogue,
        supplier_ids=detect_suppliers(con, text),
        housing_age_years=detect_housing_age(text, today),
        announced_vat_pct=detect_announced_rate(text),
        professional_premises=PROFESSIONAL.search(text) is not None,
    )
