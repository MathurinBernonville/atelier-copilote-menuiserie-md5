import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_graph_answer.db")
os.environ["COPILOTE_TODAY"] = "2026-12-15"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config, graph_answer  # noqa: E402
from app.graph_answer import AnswerStatus, VatCheck, answer_question  # noqa: E402
from app.graph_paths import UnknownNodeError  # noqa: E402
from app.question_entities import Entities  # noqa: E402
from app.rules import Decision  # noqa: E402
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


def test_slide_question_follows_client_quote_product_rule_rate(graph):
    result = ask(graph, "Quelle TVA pour la baie alu des Gaudin ?")
    assert result.understood is True
    assert len(result.items) == 1
    item = result.items[0]
    assert (item.quote_id, item.product_ref, item.vat_rate_pct, item.rule) == (
        "D2026-045", "KL-BAIE-ALU-02", 5.5, "RGE-BAIE-02")
    assert item.path == ["CLIENT-M. et Mme Gaudin", "D2026-045", "KL-BAIE-ALU-02", "RGE-BAIE-02", "TVA-5.5"]
    assert item.rule_source == "Arrêté du 17 novembre 2020 modifié 2026"
    assert item.vat_check == VatCheck.MISSING
    assert item.status == AnswerStatus.TO_CHECK
    assert any("âge du logement" in c for c in item.to_check)
    assert "5,5 %" in result.answer and "RGE-BAIE-02" in result.answer


def test_announced_rate_selects_quotes_and_flags_mismatch(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    assert {(i.quote_id, i.product_ref) for i in result.items} == {
        ("D2026-010", "KL-BAIE-ALU-02"),
        ("D2026-087", "BOIS-FEN-CHENE-06"),
        ("D2026-087", "PVC-FEN-CONF-04"),
        ("D2026-087", "PVC-PORTE-FEN-05"),
    }
    assert all(i.vat_rate_pct == 5.5 and i.vat_check == VatCheck.MISMATCH for i in result.items)
    oak = next(i for i in result.items if i.product_ref == "BOIS-FEN-CHENE-06")
    assert any("mélèze" in c for c in oak.to_check)
    assert any("Sw" in c for c in oak.to_check)
    assert "20 %" in result.answer


def test_quotes_set_aside_for_their_rate_are_listed(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    assert [(q.quote_id, q.status, q.announced_vat_pct) for q in result.skipped_quotes] == [
        ("D2026-033", "a_refaire", 5.5), ("D2026-071", "signe", 5.5), ("D2026-073", "signe", 10.0)]
    assert "D2026-073 (signé, TVA annoncée 10 %)" in result.answer


def test_quotes_without_the_asked_product_are_not_listed(graph):
    result = ask(graph, "Chez M. Le Goff, quel taux pour la baie ?")
    assert [i.quote_id for i in result.items] == ["D2026-021"]
    assert result.skipped_quotes == []


def test_quote_status_is_given(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    assert {(i.quote_id, i.quote_status) for i in result.items} == {("D2026-010", "a_chiffrer"),
                                                                   ("D2026-087", "signe")}
    assert "Devis D2026-087 (Mme Chauvin, signé)" in result.answer


def test_checks_are_joined_without_double_punctuation(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    assert "le mélèze existe aussi ; âge du logement" in result.answer
    assert ". ;" not in result.answer


def test_product_with_known_housing_age_is_confirmed(graph):
    item, = ask(graph, "Porte-fenêtre PVC dans une maison de 1978, quelle TVA ?").items
    assert (item.quote_id, item.vat_rate_pct, item.rule) == (None, 5.5, "RGE-FEN-01")
    assert item.to_check == []
    assert item.status == AnswerStatus.CONFIRMED
    assert item.path == ["PVC-PORTE-FEN-05", "RGE-FEN-01", "TVA-5.5"]


def test_strict_threshold_gives_renovation_rate(graph):
    item, = ask(graph, "Volet roulant solaire, logement de 30 ans ?").items
    assert (item.product_ref, item.vat_rate_pct, item.rule) == ("VR-SOLAIRE-BUB-08", 10.0, "TVA-RENO-STD-05")


def test_recent_housing_is_recomputed_not_read_from_graph(graph):
    item, = ask(graph, "fenêtre PVC, logement de 1 an").items
    assert (item.vat_rate_pct, item.rule) == (20.0, "TVA-NEUF-AGENC-06")
    assert item.path == ["PVC-FEN-CONF-04", "TVA-NEUF-AGENC-06", "TVA-20.0"]


def test_announced_rate_in_question_is_compared_without_quote(graph):
    item, = ask(graph, "baie alu à 5,5 %, maison de 1990 ?").items
    assert (item.announced_vat_pct, item.vat_check) == (5.5, VatCheck.MATCH)


def test_out_of_catalogue_product_gets_no_rate(graph):
    result = ask(graph, "TVA d'un volet battant bois ?")
    assert result.items == []
    assert [(o.quote_id, o.label) for o in result.out_of_catalogue] == [(None, "Volet battant bois")]
    assert "Absent du référentiel" in result.answer


def test_window_without_material_says_why_instead_of_absent(graph):
    result = ask(graph, "j'ai un client à Angers qui veut changer ses fenêtres")
    assert result.items == []
    assert "Matériau non précisé" in result.answer
    assert "Absent du référentiel" not in result.answer


def test_quote_out_of_catalogue_item_is_explained(graph):
    result = ask(graph, "Quelle TVA pour les devis des Gaudin ?")
    assert "Volet battant bois (devis D2026-077) : Absent du référentiel" in result.answer


def test_electric_shutter_gets_a_rate_with_a_warning(graph):
    item, = ask(graph, "volet électrique, maison de 1990").items
    assert (item.product_ref, item.vat_rate_pct, item.rule) == ("VR-ELEC-SOMFY-09", 5.5, "RGE-VOLET-04")
    assert item.status == AnswerStatus.TO_CHECK
    assert any("volet roulant" in c for c in item.to_check)


def test_client_only_question_covers_all_quotes_and_out_of_catalogue_items(graph):
    result = ask(graph, "Quelle TVA pour les devis des Gaudin ?")
    assert {i.quote_id for i in result.items} == {
        "D2026-012", "D2026-042", "D2026-045", "D2026-049", "D2026-057", "D2026-077"}
    assert [(o.quote_id, o.label) for o in result.out_of_catalogue] == [("D2026-077", "Volet battant bois")]


def test_unknown_product_for_client_is_not_invented(graph):
    result = ask(graph, "Et le volet roulant solaire des Gaudin ?")
    assert result.understood is True
    assert result.items == []
    assert "Aucun devis" in result.answer and "Gaudin" in result.answer


def test_question_without_entities_asks_for_details(graph):
    result = ask(graph, "Bonjour, ça va ?")
    assert (result.understood, result.items, result.out_of_catalogue) == (False, [], [])
    assert "Précisez" in result.answer



def test_short_answer_gives_rate_and_both_reasons_when_housing_age_is_known(graph):
    result = ask(graph, "un client veut changer ses fenêtres pvc dans une maison construite en 1975")
    item, = result.items
    assert item.short_answer == ("Fenêtre PVC 2 vantaux profil Elegant ThermoFibra : TVA à 5,5 %, car logement "
                                 "de plus de 2 ans et produit assez isolant (critère RGE atteint).")
    assert result.short_answer == item.short_answer


def test_short_answer_states_the_housing_age_condition_when_unknown(graph):
    item, = ask(graph, "Quelle TVA pour la baie alu des Gaudin ?").items
    assert item.short_answer == (
        "Devis D2026-045, Baie coulissante 2 vantaux alu à rupture thermique : TVA à 5,5 % si le logement a plus "
        "de 2 ans, car produit assez isolant (critère RGE atteint). Le devis n'indique pas de TVA. "
        "À vérifier avant de l'annoncer (voir le détail).")


def test_short_answer_warns_when_the_quote_announces_another_rate(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    assert all("Attention : le taux annoncé (20 %) n'est pas le bon." in i.short_answer for i in result.items)


def test_short_answer_confirms_a_correct_announced_rate(graph):
    item, = ask(graph, "baie alu à 5,5 %, maison de 1990 ?").items
    assert item.short_answer.endswith("Le taux annoncé (5,5 %) est le bon.")


def test_short_answer_explains_the_renovation_rate(graph):
    item, = ask(graph, "Volet roulant solaire, logement de 30 ans ?").items
    assert "TVA à 10 %, car logement de plus de 2 ans, mais produit pas assez isolant pour le taux réduit." \
        in item.short_answer


@pytest.mark.parametrize("question, reason", [
    ("fenêtre PVC, logement de 1 an", "car logement de moins de 2 ans (taux normal)"),
    ("fenêtre alu pour un local commercial, maison de 1990", "car local professionnel (taux normal)"),
])
def test_short_answer_explains_the_normal_rate(graph, question, reason):
    item, = ask(graph, question).items
    assert f"TVA à 20 %, {reason}." in item.short_answer


def test_normal_rate_reason_for_fitting_comes_first():
    fitting = {"categorie": "Agencement sur mesure", "designation": "Dressing sur mesure"}
    decision = Decision(20.0, "TVA-NEUF-AGENC-06", "")
    entities = Entities(professional_premises=True)
    assert graph_answer.rate_reason(decision, fitting, entities) == "agencement sur mesure (taux normal)"


def test_short_answer_for_out_of_catalogue_product(graph):
    result = ask(graph, "TVA d'un volet battant bois ?")
    assert result.short_answer == "Volet battant bois : Absent du référentiel, non chiffré. Aucun taux proposé."


def test_short_answer_for_out_of_catalogue_item_of_a_quote(graph):
    result = ask(graph, "Quelle TVA pour les devis des Gaudin ?")
    assert "Volet battant bois (devis D2026-077) : pas dans le catalogue de Bruno, aucun taux proposé." \
        in result.short_answer


def test_short_answer_gives_the_reason_when_material_is_missing(graph):
    result = ask(graph, "est ce qu'on a encore des fenetre")
    assert result.short_answer == "Fenêtre : Matériau non précisé : non chiffrée. Aucun taux proposé."
    assert "pas dans le catalogue" not in result.short_answer


def test_not_understood_message_says_what_can_be_asked(graph):
    result = ask(graph, "quelles sont nos catalogues de produit")
    assert result.understood is False
    assert "seulement aux questions de TVA" in result.short_answer


def test_short_answer_when_no_quote_matches(graph):
    result = ask(graph, "Et le volet roulant solaire des Gaudin ?")
    assert result.short_answer == "Aucun devis de M. et Mme Gaudin ne correspond à la question."


def test_short_answer_when_not_understood(graph):
    assert ask(graph, "Bonjour, ça va ?").short_answer == graph_answer.NOT_UNDERSTOOD


def test_answer_text_starts_with_short_answer_then_details(graph):
    result = ask(graph, "Mme Chauvin, j'ai mis 20 %, c'est bon ?")
    short, details = result.answer.split("\n\nDétails :\n")
    assert short == result.short_answer
    assert "Devis non retenus" in details and "RGE-BAIE-02" in details


@pytest.mark.parametrize("question", [
    "Quelle TVA pour les devis des Gaudin ?",
    "Mme Chauvin, j'ai mis 20 %, c'est bon ?",
    "fenêtre PVC, logement de 1 an",
])
def test_every_cited_node_exists_in_graph(graph, question):
    for item in ask(graph, question).items:
        for node_id in item.path:
            assert graph.execute("SELECT 1 FROM graph_nodes WHERE id = ?", (node_id,)).fetchone(), node_id


def test_rule_missing_from_graph_is_refused(graph, monkeypatch):
    monkeypatch.setattr(graph_answer, "decider_tva",
                        lambda *args: Decision(5.5, "REGLE-INVENTEE", "explication", [], "source"))
    with pytest.raises(UnknownNodeError):
        ask(graph, "baie alu, maison de 1990")


def test_api_route(graph):
    from app.main import app
    client = TestClient(app)
    response = client.post("/knowledge/question", json={"question": "Quelle TVA pour la baie alu des Gaudin ?"})
    assert response.status_code == 200
    assert response.json()["items"][0]["rule"] == "RGE-BAIE-02"
    assert client.post("/knowledge/question", json={"question": ""}).status_code == 422
