import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DB_PATH", str(Path(__file__).parent / "test_alertes.db"))
os.environ.setdefault("COPILOTE_TODAY", "2026-12-18")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from etl import build_db  # noqa: E402


@pytest.fixture(scope="module")
def client():
    valides = Path(__file__).parent / "test_alertes_valides.db"
    valides.unlink(missing_ok=True)
    avant, config.VALIDES_PATH = config.VALIDES_PATH, valides
    build_db.build().close()
    from app.main import app
    yield TestClient(app)
    config.VALIDES_PATH = avant
    valides.unlink(missing_ok=True)


def une_alerte(client, type_=None):
    return next(a for a in client.get("/alertes").json()["alertes"] if type_ in (None, a["type"]))


def corps(a, commentaire=""):
    return {"type": a["type"], "cible": a["cible"], "commentaire": commentaire}


def test_traiter_masque_puis_rouvrir_reaffiche(client):
    avant = client.get("/alertes").json()
    a = avant["alertes"][0]
    r = client.post("/alertes/traiter", json=corps(a, "Client rappelé le 17/12"))
    assert r.status_code == 200 and r.json()["commentaire"] == "Client rappelé le 17/12"
    apres = client.get("/alertes").json()
    assert apres["total"] == avant["total"] - 1 and apres["nb_traitees"] == avant["nb_traitees"] + 1
    assert all((x["type"], x["cible"]) != (a["type"], a["cible"]) for x in apres["alertes"])
    traitee = next(x for x in apres["traitees"] if x["cible"] == a["cible"] and x["type"] == a["type"])
    assert traitee["traitement"]["commentaire"] == "Client rappelé le 17/12" and traitee["message"] == a["message"]
    assert client.post("/alertes/rouvrir", json=corps(a)).status_code == 200
    final = client.get("/alertes").json()
    assert final["total"] == avant["total"] and final["nb_traitees"] == avant["nb_traitees"]


def test_alerte_inexistante_ou_type_inconnu(client):
    assert client.post("/alertes/traiter", json={"type": "devis_sans_reponse", "cible": "DEV-INCONNU"}).status_code == 404
    assert client.post("/alertes/traiter", json={"type": "nimporte", "cible": "x"}).status_code == 422
    assert client.post("/alertes/traiter", json={"type": "accord_expire", "cible": ""}).status_code == 422
    assert client.post("/alertes/traiter", json={"type": "accord_expire", "cible": "x", "commentaire": "y" * 301}).status_code == 422


def test_rouvrir_une_alerte_non_traitee_404(client):
    a = une_alerte(client)
    assert client.post("/alertes/rouvrir", json=corps(a)).status_code == 404


def test_traiter_deux_fois_met_a_jour_le_commentaire(client):
    a = une_alerte(client)
    client.post("/alertes/traiter", json=corps(a, "premier"))
    client.post("/alertes/traiter", json=corps(a, "second"))
    traitees = [x for x in client.get("/alertes").json()["traitees"] if x["cible"] == a["cible"] and x["type"] == a["type"]]
    assert len(traitees) == 1 and traitees[0]["traitement"]["commentaire"] == "second"
    client.post("/alertes/rouvrir", json=corps(a))
