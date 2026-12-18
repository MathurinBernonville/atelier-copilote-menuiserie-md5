import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_question_entities.db")

import pytest  # noqa: E402

from app import config  # noqa: E402
from app.question_entities import detect_entities  # noqa: E402
from etl import build_db  # noqa: E402

TODAY = date(2026, 12, 15)


@pytest.fixture(scope="module")
def graph():
    con = build_db.build()
    yield con
    con.close()
    config.DB_PATH.unlink(missing_ok=True)


def refs(entities):
    return [p.ref for p in entities.products]


def test_client_and_product_from_slide_question(graph):
    found = detect_entities(graph, "Quelle TVA pour la baie alu des Gaudin ?", TODAY)
    assert found.client_ids == ["CLIENT-M. et Mme Gaudin"]
    assert refs(found) == ["KL-BAIE-ALU-02"]
    assert found.products[0].match_level == "exact"


def test_client_keyword_must_be_a_whole_word(graph):
    assert detect_entities(graph, "TVA d'un placard sur mesure ?", TODAY).client_ids == []


def test_client_match_ignores_case_and_accents(graph):
    assert detect_entities(graph, "chauvin, c'est bon ?", TODAY).client_ids == ["CLIENT-Mme Chauvin"]


@pytest.mark.parametrize("question, client_id", [
    ("Le devis de M. Le Goff", "CLIENT-M. Le Goff"),
    ("Le devis de Mme Chauvin", "CLIENT-Mme Chauvin"),
    ("La copro du Lac", "CLIENT-Copro. Résidence du Lac"),
])
def test_civility_and_articles_do_not_match_other_clients(graph, question, client_id):
    assert detect_entities(graph, question, TODAY).client_ids == [client_id]


@pytest.mark.parametrize("question, age", [
    ("Porte-fenêtre PVC dans une maison de 1978", 48),
    ("fenêtre alu, logement de 10 ans", 10),
    ("fenêtre PVC, logement de 1 an", 1),
    ("fenêtre alu", None),
])
def test_housing_age(graph, question, age):
    assert detect_entities(graph, question, TODAY).housing_age_years == age


@pytest.mark.parametrize("question, rate", [
    ("Mme Chauvin, j'ai mis 20 %, c'est bon ?", 20.0),
    ("baie alu à 5,5% ?", 5.5),
    ("baie alu ?", None),
])
def test_announced_vat(graph, question, rate):
    assert detect_entities(graph, question, TODAY).announced_vat_pct == rate


def test_supplier(graph):
    assert detect_entities(graph, "Quels devis dépendent de K-Line ?", TODAY).supplier_ids == ["K-Line"]


def test_several_products(graph):
    found = detect_entities(graph, "baie coulissante et porte d'entrée alu", TODAY)
    assert sorted(refs(found)) == ["KL-BAIE-ALU-02", "KL-PORTE-ALU-03"]


def labels(entities):
    return [o.label for o in entities.out_of_catalogue]


@pytest.mark.parametrize("question", ["TVA d'un volet battant bois ?", "TVA d'un volet bois ?"])
def test_wooden_or_hinged_shutter_is_out_of_catalogue(graph, question):
    found = detect_entities(graph, question, TODAY)
    assert refs(found) == []
    assert labels(found) == ["Volet battant bois"]
    assert "Absent du référentiel" in found.out_of_catalogue[0].reason


@pytest.mark.parametrize("question, ref", [
    ("TVA d'un volet électrique ?", "VR-ELEC-SOMFY-09"),
    ("TVA d'un volet solaire ?", "VR-SOLAIRE-BUB-08"),
])
def test_shutter_without_type_is_read_as_rolling_shutter(graph, question, ref):
    found = detect_entities(graph, question, TODAY)
    assert refs(found) == [ref]
    assert labels(found) == []
    assert any("volet roulant" in w for w in found.products[0].warnings)


def test_rolling_shutter_keeps_no_extra_warning(graph):
    found = detect_entities(graph, "TVA d'un volet roulant solaire ?", TODAY)
    assert refs(found) == ["VR-SOLAIRE-BUB-08"]
    assert found.products[0].warnings == []


def test_window_without_material_keeps_the_reason(graph):
    found = detect_entities(graph, "un client à Angers qui veut changer ses fenêtres", TODAY)
    assert labels(found) == ["Fenêtre"]
    assert "Matériau non précisé" in found.out_of_catalogue[0].reason


def test_nothing_recognised(graph):
    found = detect_entities(graph, "Bonjour, ça va ?", TODAY)
    assert (found.client_ids, found.products, found.out_of_catalogue, found.supplier_ids) == ([], [], [], [])


def test_professional_premises(graph):
    assert detect_entities(graph, "fenêtre alu pour un local commercial", TODAY).professional_premises is True
    assert detect_entities(graph, "fenêtre alu", TODAY).professional_premises is False
