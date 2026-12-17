import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_supplier_answer.db")
os.environ["COPILOTE_TODAY"] = "2026-12-15"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.graph_answer import answer_question  # noqa: E402
from app.graph_schema import Relation  # noqa: E402
from app.supplier_answer import AgreementStatus, agreement_status, is_supplier_question, related_step  # noqa: E402
from etl import build_db  # noqa: E402

TODAY = date(2026, 12, 15)


@pytest.fixture(scope="module")
def graph():
    con = build_db.build()
    yield con
    con.close()
    config.DB_PATH.unlink(missing_ok=True)


def ask(graph, question):
    return answer_question(graph, question, TODAY)


@pytest.mark.parametrize("question, expected", [
    ("Quel fournisseur a un accord actif ?", True),
    ("Qui fournit la baie alu ?", True),
    ("Quelle remise chez K-Line ?", True),
    ("Quelle TVA pour la baie alu des Gaudin ?", False),
    ("Mme Chauvin, j'ai mis 20 %, c'est bon ?", False),
])
def test_supplier_questions_are_recognised(question, expected):
    assert is_supplier_question(question) is expected


def test_active_agreements_are_listed_with_their_status(graph):
    result = ask(graph, "Quel fournisseur a un accord actif ?")
    assert result.understood is True
    assert result.items == []
    assert [(s.supplier, s.agreement_status, s.discount_pct) for s in result.suppliers] == [
        ("K-Line", AgreementStatus.ACTIVE, 8.0),
        ("Deceuninck", AgreementStatus.ACTIVE, 5.0),
        ("Bubendorff", AgreementStatus.ACTIVE, 6.0),
        ("Somfy / Bubendorff", AgreementStatus.ACTIVE, 6.0),
        ("Millet Portes & Fenêtres", AgreementStatus.EXPIRED, 0.0),
        ("Atelier Michel (Fabrication)", AgreementStatus.NONE, None),
    ]


def test_active_agreement_short_answer_gives_discount_end_date_and_warning(graph):
    k_line = ask(graph, "Quel fournisseur a un accord actif ?").suppliers[0]
    assert k_line.path == ["K-Line", "ACCORD-K-Line"]
    assert (k_line.days_left, k_line.expiring_soon) == (16, True)
    assert k_line.short_answer == ("K-Line : accord actif, remise de 8 % jusqu'au 31/12/2026 (dans 16 jours). "
                                   "À renouveler bientôt.")


def test_product_question_walks_product_supplier_agreement(graph):
    result = ask(graph, "Qui fournit la baie alu ?")
    item, = result.suppliers
    assert (item.product_ref, item.supplier) == ("KL-BAIE-ALU-02", "K-Line")
    assert item.path == ["KL-BAIE-ALU-02", "K-Line", "ACCORD-K-Line"]
    assert result.short_answer == ("Baie coulissante 2 vantaux alu à rupture thermique : fournisseur K-Line, "
                                   "accord actif, remise de 8 % jusqu'au 31/12/2026 (dans 16 jours). "
                                   "À renouveler bientôt.")


def test_supplier_named_by_its_first_word_is_found(graph):
    item, = ask(graph, "L'accord avec Millet est-il encore valable ?").suppliers
    assert (item.supplier, item.agreement_status) == ("Millet Portes & Fenêtres", AgreementStatus.EXPIRED)
    assert item.short_answer == "Millet Portes & Fenêtres : accord expiré depuis le 30/06/2026, aucune remise."


def test_in_house_product_has_no_agreement(graph):
    item, = ask(graph, "Qui fournit la fenêtre bois chêne ?").suppliers
    assert (item.supplier, item.agreement_status) == ("Atelier Michel (Fabrication)", AgreementStatus.NONE)
    assert item.path == ["BOIS-FEN-CHENE-06", "Atelier Michel (Fabrication)"]
    assert item.short_answer.endswith("fournisseur Atelier Michel (Fabrication), pas d'accord fournisseur, "
                                      "aucune remise.")


def test_client_question_uses_the_products_of_its_quotes(graph):
    result = ask(graph, "Quels fournisseurs pour les devis des Gaudin ?")
    assert {(s.product_ref, s.supplier) for s in result.suppliers} == {
        ("BOIS-FEN-CHENE-06", "Atelier Michel (Fabrication)"),
        ("KL-BAIE-ALU-02", "K-Line"),
        ("KL-FEN-ALU-01", "K-Line"),
        ("KL-PORTE-ALU-03", "K-Line"),
        ("PVC-PORTE-FEN-05", "Deceuninck"),
        ("VR-ELEC-SOMFY-09", "Somfy / Bubendorff"),
    }


def test_vat_question_has_no_supplier_lines(graph):
    assert ask(graph, "Quelle TVA pour la baie alu des Gaudin ?").suppliers == []


def test_answer_text_cites_the_source_sheet(graph):
    result = ask(graph, "Qui fournit la baie alu ?")
    assert "Accords_Fournisseurs" in result.answer
    assert "KL-BAIE-ALU-02 → K-Line → ACCORD-K-Line" in result.answer


@pytest.mark.parametrize("props, status", [
    ({"actif": True, "remise_pct": 8.0, "fin": "2026-12-31"}, AgreementStatus.ACTIVE),
    ({"actif": True, "remise_pct": 8.0, "fin": "2026-12-01"}, AgreementStatus.EXPIRED),
    ({"actif": False, "remise_pct": 0.0, "fin": "2026-06-30"}, AgreementStatus.EXPIRED),
    ({"actif": False, "remise_pct": 5.0, "fin": "2027-06-30"}, AgreementStatus.INACTIVE),
])
def test_agreement_status_follows_the_pricing_rule(props, status):
    assert agreement_status(props, TODAY) == status


def test_related_step_follows_only_the_asked_relation(graph):
    assert related_step(graph, "KL-BAIE-ALU-02", Relation.FALLS_UNDER).node_id == "RGE-BAIE-02"
    assert related_step(graph, "KL-BAIE-ALU-02", Relation.SUPPLIED_BY).node_id == "K-Line"
    assert related_step(graph, "Atelier Michel (Fabrication)", Relation.HAS_AGREEMENT) is None


def test_every_cited_node_exists(graph):
    for item in ask(graph, "Quel fournisseur a un accord actif ?").suppliers:
        for node_id in item.path:
            assert graph.execute("SELECT 1 FROM graph_nodes WHERE id = ?", (node_id,)).fetchone(), node_id


def test_api_route_returns_suppliers(graph):
    from app.main import app
    response = TestClient(app).post("/knowledge/question", json={"question": "Qui fournit la baie alu ?"})
    assert response.status_code == 200
    assert response.json()["suppliers"][0]["supplier"] == "K-Line"
