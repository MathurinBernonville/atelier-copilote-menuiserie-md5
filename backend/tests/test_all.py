import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test.db")
os.environ["COPILOTE_TODAY"] = "2026-12-15"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from etl import build_db  # noqa: E402
from etl.clean_devis import norm_id, parse_date, parse_montant, parse_tva  # noqa: E402


@pytest.fixture(scope="module")
def client():
    build_db.build().close()
    from app.main import app
    yield TestClient(app)
    Path(os.environ["DB_PATH"]).unlink(missing_ok=True)


def test_nettoyage():
    assert norm_id("D2") == "D2026-002" and norm_id("2026/7") == "D2026-007"
    assert parse_montant("8 330€") == 8330 and parse_montant("~2150") == 2150
    assert str(parse_date("17-10-26")[0]) == "2026-10-17"
    d, note = parse_date("11/10")
    assert str(d) == "2026-10-11" and "supposée" in note
    assert parse_tva("5,5 RGE") == (5.5, True) and parse_tva("?") == (None, False)


def test_pas_de_doublon_ni_vide(client):
    n = len(client.get("/devis?limit=500").json())
    assert n == 95


def test_tva_fenetre_rge_mais_sw_a_verifier(client):
    r = client.get("/referentiel/tva", params={"produit": "PVC-FEN-CONF-04", "age_logement_ans": 47}).json()
    assert r["taux_tva_pct"] == 5.5 and r["regle"] == "RGE-FEN-01"
    assert r["statut"] == "a_verifier" and any("Sw" in x for x in r["a_verifier"])
    assert "278-0 bis A" in r["source"] or r["source"]


def test_tva_volet_solaire_refuse_a_la_lettre(client):
    r = client.get("/referentiel/tva", params={"produit": "VR-SOLAIRE-BUB-08", "age_logement_ans": 20}).json()
    assert r["taux_tva_pct"] == 10.0  # Delta R = 0.22, la règle exige > 0.22
    r2 = client.get("/referentiel/tva", params={"produit": "VR-ELEC-SOMFY-09", "age_logement_ans": 20}).json()
    assert r2["taux_tva_pct"] == 5.5


def test_tva_agencement_et_logement_recent(client):
    assert client.get("/referentiel/tva", params={"produit": "AGENC-DRESSING-10", "age_logement_ans": 30}).json()["taux_tva_pct"] == 20
    assert client.get("/referentiel/tva", params={"produit": "KL-BAIE-ALU-02", "age_logement_ans": 1}).json()["taux_tva_pct"] == 20


def test_age_inconnu_signale(client):
    r = client.get("/referentiel/tva", params={"produit": "KL-BAIE-ALU-02"}).json()
    assert r["statut"] == "a_verifier"


def test_alertes_accords(client):
    a = client.get("/alertes").json()["alertes"]
    assert any(x["type"] == "accord_expire" and x["cible"] == "Millet Portes & Fenêtres" for x in a)
    assert sum(x["type"] == "accord_bientot_expire" for x in a) == 4


def test_dashboard_et_graphe(client):
    k = client.get("/dashboard").json()["kpi"]
    assert k["total"] == 95 and k["signes"] + k["perdus"] > 0
    g = client.get("/referentiel/graphe/PVC-FEN-CONF-04").json()
    assert {e["rel"] for e in g["sortants"]} == {"FOURNI_PAR", "RELEVE_DE"}
    assert client.get("/referentiel/graphe/xxx").status_code == 404
