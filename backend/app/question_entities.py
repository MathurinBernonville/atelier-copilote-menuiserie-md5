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
class Entities:
    client_ids: list[str] = field(default_factory=list)
    products: list[ProductMention] = field(default_factory=list)
    out_of_catalogue: list[str] = field(default_factory=list)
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
            if any(contains_word(text, norm(part).strip()) for part in label.split("/"))]


def detect_products(con: sqlite3.Connection, question: str) -> tuple[list[ProductMention], list[str]]:
    catalogue = {r["ref"]: dict(r) for r in con.execute("SELECT * FROM produits")}
    products: list[ProductMention] = []
    out_of_catalogue: list[str] = []
    for segment in SEGMENT_SEPARATOR.split(question):
        match = reconnaitre(segment, catalogue)
        if match is None:
            continue
        if match["produit"] is None:
            out_of_catalogue.append(match["libelle"])
        elif match["produit"] not in [p.ref for p in products]:
            products.append(ProductMention(match["produit"], match["niveau"], match["alertes"]))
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
