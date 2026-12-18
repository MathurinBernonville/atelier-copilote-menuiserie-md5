import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DB_PATH"] = str(Path(__file__).parent / "test_notes.db")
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


def extraire(client, note):
    texte = client.get(f"/notes/{note}").json()["texte"]
    return client.post("/pre-devis/extraire", json={"texte": texte}).json()


def lignes(x):
    return {l["produit"]: l["quantite"] for l in x["fiche"]["lignes"]}


def messages(x):
    return " ".join(p["message"] for p in x["points_a_verifier"])


def test_quatre_notes_listees(client):
    assert [n["id"] for n in client.get("/notes").json()] == ["note_01", "note_02", "note_03", "note_04"]
    assert client.get("/notes/inconnue").status_code == 404


def test_note_gaudin(client):
    x = extraire(client, "note_01")
    assert x["client_reconnu"] == "M. et Mme Gaudin"
    assert lignes(x) == {"KL-BAIE-ALU-02": 1, "PVC-FEN-CONF-04": 1, "VR-ELEC-SOMFY-09": 3}
    assert x["fiche"]["age_logement_ans"] == 48 and x["fiche"]["depose_totale"] is True
    assert x["fiche"]["etage_sans_ascenseur"] is False
    m = messages(x)
    assert "240 cm" in m and "Accès étroit" in m  # largeur hors standard et accès signalés, pas décidés
    assert x["statut"] == "brouillon_a_valider" and x["validation_humaine_requise"] is True


def test_gaudin_chiffre_de_bout_en_bout(client):
    # fournitures 1470 + 435 + 3 x 710,50 ; pose +25 % : 309,65 + 137,50 + 412,50 ; TVA 5,5 % partout
    x = extraire(client, "note_01")
    r = client.post("/pre-devis/chiffrer", json=x["fiche"]).json()
    assert r["total_ht"] == 4896.15 and r["total_tva"] == 269.29 and r["total_ttc"] == 5165.44
    assert not any("Sw" in a for a in r["avertissements"])  # Sw relevé sur le devis exemple


def test_note_pasquier_fenetre_cintree_exclue(client):
    x = extraire(client, "note_02")
    assert lignes(x) == {"PVC-FEN-CONF-04": 3}  # 4 fenêtres dont 1 cintrée : 3 chiffrées
    assert x["ouvrages_non_chiffres"] == 1 and x["budget_max"] == 6000
    assert x["fiche"]["etage_sans_ascenseur"] is True and x["fiche"]["age_logement_ans"] is None
    assert "Âge du logement absent" in messages(x)
    assert any(p["gravite"] == "bloquant" and "cintrée" in p["message"] for p in x["points_a_verifier"])


def test_note_sci_tilleuls(client):
    x = extraire(client, "note_03")
    assert lignes(x) == {"KL-FEN-ALU-01": 12, "KL-PORTE-ALU-03": 6}
    assert {l["niveau"] for l in x["lignes_extraites"]} == {"approchante"}
    assert any(p["gravite"] == "bloquant" and "Local commercial" in p["message"] for p in x["points_a_verifier"])
    assert "2 fois" in " ".join(x["informations"])


def test_note_rouxel_vocal(client):
    x = extraire(client, "note_04")
    assert lignes(x) == {"KL-PORTE-ALU-03": 1}
    assert x["ouvrages_non_chiffres"] == 1 and "on verra plus tard" in messages(x)


def test_rien_a_chiffrer_est_dit(client):
    x = client.post("/pre-devis/extraire", json={"texte": "appeler le comptable demain"}).json()
    assert x["fiche"] is None and "Aucun ouvrage reconnu" in messages(x)


def test_extracteur_llm_non_branche_et_entrees_validees(client):
    assert client.post("/pre-devis/extraire?mode=llm", json={"texte": "abc def"}).status_code == 501
    assert client.post("/pre-devis/extraire", json={"texte": "a"}).status_code == 422


def test_anciens_devis_controles(client):
    d = {x["numero"]: x for x in client.get("/devis-anciens").json()}
    assert len(d) == 5
    assert any("sans attestation" in a for a in d["D2026-099"]["anomalies"])
    assert any("Pose incluse" in a for a in d["DV31"]["anomalies"])
    assert any("+41 %" in a for a in d["DV90"]["anomalies"])  # 612 € contre 435 € au référentiel
    types = [a["type"] for a in client.get("/alertes").json()["alertes"]]
    assert types.count("devis_sans_attestation") == 2


def test_planning_ecarts(client):
    e = client.get("/planning/ecarts").json()
    assert e["poses_terminees"] == 92 and e["poses_a_venir"] == 17
    assert e["h_prevues"] == 908 and e["h_reelles"] == 1005 and e["ecart_pct"] == 10.7
    assert e["par_cause"][0]["cause"] == "client absent"
