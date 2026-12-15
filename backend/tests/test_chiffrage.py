import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_chiffrage.db")
os.environ["COPILOTE_TODAY"] = "2026-12-15"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from etl import build_db  # noqa: E402


@pytest.fixture(scope="module")
def client():
    build_db.build().close()
    from app.main import app
    yield TestClient(app)
    Path(os.environ["DB_PATH"]).unlink(missing_ok=True)


def post(client, **fiche):
    return client.post("/pre-devis/chiffrer", json=fiche)


def test_baie_etage_sans_ascenseur_chiffre_exact(client):
    # 1470 fourniture ; pose 4,5 h x 1,15 = 5,175 h -> 5,18 h x 55 = 284,90 ; TVA 5,5 % (baie, Uw 1,40)
    r = post(client, age_logement_ans=47, etage_sans_ascenseur=True,
             lignes=[{"produit": "KL-BAIE-ALU-02", "quantite": 1}]).json()
    l = r["lignes"][0]
    assert l["fourniture_ht"] == 1470.0 and l["heures_pose"] == 5.18 and l["pose_ht"] == 284.9
    assert l["taux_tva_pct"] == 5.5 and l["tva"] == 96.52  # 1754,90 x 5,5 %
    assert r["statut"] == "brouillon_a_valider" and r["validation_humaine_requise"] is True


def test_totaux_coherents_et_mentions(client):
    r = post(client, age_logement_ans=30, lignes=[{"produit": "PVC-FEN-CONF-04", "quantite": 4},
                                                  {"produit": "AGENC-DRESSING-10", "quantite": 1}]).json()
    assert round(r["total_ht"] + r["total_tva"], 2) == r["total_ttc"]
    assert {t["taux_pct"] for t in r["tva_par_taux"]} == {5.5, 20.0}
    assert round(sum(l["total_ht"] for l in r["lignes"]), 2) == r["total_ht"]
    assert any("RGE" in m for m in r["mentions_obligatoires"])


def test_remise_accord_actif_et_expire(client):
    k = post(client, age_logement_ans=20, lignes=[{"produit": "KL-FEN-ALU-01"}]).json()["lignes"][0]
    assert k["remise_fournisseur_pct"] == 8.0 and k["cout_achat_net_ht"] == 386.4  # 420 x 0,92
    m = post(client, age_logement_ans=20, lignes=[{"produit": "BOIS-FEN-MELEZE-13"}]).json()
    assert m["lignes"][0]["remise_fournisseur_pct"] == 0.0


def test_inconnues_signalees_pas_devinees(client):
    r = post(client, lignes=[{"produit": "PVC-FEN-CONF-04"}]).json()
    assert r["lignes"][0]["tva_a_verifier"] is True
    assert any("Âge du logement inconnu" in a for a in r["avertissements"])


def test_validation_entrees(client):
    assert post(client, lignes=[{"produit": "NOPE"}]).status_code == 422
    assert post(client, lignes=[]).status_code == 422
    assert post(client, lignes=[{"produit": "PVC-FEN-CONF-04", "quantite": 0}]).status_code == 422
