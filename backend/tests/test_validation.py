import io
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DB_PATH", str(Path(__file__).parent / "test_validation.db"))
os.environ.setdefault("COPILOTE_TODAY", "2026-12-18")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from app import config  # noqa: E402
from etl import build_db  # noqa: E402

RAW_ANCIENS = config.RAW / "anciens_devis"


@pytest.fixture(scope="module")
def client():
    valides = Path(__file__).parent / "test_validation_valides.db"
    valides.unlink(missing_ok=True)
    avant, config.VALIDES_PATH = config.VALIDES_PATH, valides  # lu à chaque connexion : isole les tests
    build_db.build().close()
    from app.main import app
    yield TestClient(app)
    config.VALIDES_PATH = avant
    valides.unlink(missing_ok=True)
    Path(config.DB_PATH).unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def sans_code(monkeypatch):
    monkeypatch.delenv("VALIDATION_CODE", raising=False)


def fiche_gaudin(client):
    texte = client.get("/notes/note_01").json()["texte"]
    return client.post("/pre-devis/extraire", json={"texte": texte}).json()["fiche"]


def texte_pdf(octets):
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(octets)).pages)


def valider(client, fiche, **extra):
    return client.post("/devis-valides", json={"fiche": fiche, "avertissements_pris_en_compte": True, **extra})


# ---------- Validation ----------

def test_le_serveur_recalcule_et_ignore_les_montants_envoyes(client):
    fiche = fiche_gaudin(client)
    r = valider(client, fiche, total_ttc=1.0, chiffrage={"total_ttc": 1.0})
    assert r.status_code == 200, r.text
    assert r.json()["total_ttc"] == 5165.44
    assert r.json()["chiffrage"]["statut"] == "brouillon_a_valider"  # l'état du calcul est conservé tel quel


def test_age_inconnu_refuse(client):
    fiche = fiche_gaudin(client)
    fiche["age_logement_ans"] = None
    r = valider(client, fiche)
    assert r.status_code == 409 and "Âge" in r.json()["detail"]


def test_avertissements_a_accuser_reception(client):
    fiche = fiche_gaudin(client)
    fiche["hyper_centre"] = True  # prépare un cas à avertissements si le moteur en produit
    sans = client.post("/devis-valides", json={"fiche": fiche, "avertissements_pris_en_compte": False})
    chiffre = client.post("/pre-devis/chiffrer", json=fiche).json()
    if chiffre["avertissements"]:
        assert sans.status_code == 409
        assert valider(client, fiche).status_code == 200
    else:
        assert sans.status_code == 200


def test_fiche_invalide_refusee(client):
    r = client.post("/devis-valides", json={"fiche": {"client": "X", "lignes": []}})
    assert r.status_code == 422


def test_numerotation_sequentielle_et_liste(client):
    a = valider(client, fiche_gaudin(client)).json()["numero"]
    b = valider(client, fiche_gaudin(client)).json()["numero"]
    assert re.fullmatch(r"DEV-2026-\d{4}-\d{3}", a) and a[:-3] == b[:-3]  # même jour, numéros distincts
    assert int(b[-3:]) == int(a[-3:]) + 1
    numeros = [d["numero"] for d in client.get("/devis-valides").json()]
    assert a in numeros and b in numeros


def test_devis_valide_inconnu_404(client):
    assert client.get("/devis-valides/DEV-0000-0000-000").status_code == 404
    assert client.get("/devis-valides/DEV-0000-0000-000/pdf").status_code == 404


def test_code_de_validation(client, monkeypatch):
    monkeypatch.setenv("VALIDATION_CODE", "secret-demo")
    assert client.get("/devis-valides/config").json() == {"code_requis": True}
    fiche = fiche_gaudin(client)
    avant = len(client.get("/devis-valides").json())
    assert valider(client, fiche).status_code == 403
    assert valider(client, fiche, code="mauvais").status_code == 403
    assert len(client.get("/devis-valides").json()) == avant
    assert valider(client, fiche, code="secret-demo").status_code == 200
    monkeypatch.delenv("VALIDATION_CODE")
    assert client.get("/devis-valides/config").json() == {"code_requis": False}


def test_validation_survit_a_la_reconstruction_de_la_base(client):
    numero = valider(client, fiche_gaudin(client)).json()["numero"]
    build_db.build().close()  # supprime et recrée la base de référence
    assert client.get(f"/devis-valides/{numero}").status_code == 200


# ---------- PDF du devis ----------

def test_pdf_reprend_les_montants_valides(client):
    dv = valider(client, fiche_gaudin(client)).json()
    r = client.get(f"/devis-valides/{dv['numero']}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and dv["numero"] in r.headers["content-disposition"]
    t = texte_pdf(r.content).replace("\u202f", " ")
    for attendu in (dv["numero"], "Gaudin", "4 896,15 €", "269,29 €", "5 165,44 €", "Baie coulissante", "validé par Bruno"):
        assert attendu in t, attendu
    assert "attestation" in t.lower()  # TVA réduite : l'attestation est rappelée
    assert "données fictives" in t


def test_pdf_sans_donnees_internes(client):
    dv = valider(client, fiche_gaudin(client)).json()
    t = texte_pdf(client.get(f"/devis-valides/{dv['numero']}/pdf").content).lower()
    for interdit in ("marge", "remise fournisseur", "prix d'achat", "coût d'achat", "cout d'achat", "hypothèse"):
        assert interdit not in t, interdit


def test_pdf_echappe_le_texte_libre(client):
    dv = valider(client, fiche_gaudin(client), ouvrages_non_chiffres=["fenêtre <b>cintrée</b> & <i>autre"]).json()
    r = client.get(f"/devis-valides/{dv['numero']}/pdf")
    assert r.status_code == 200
    assert "<b>cintrée</b> & <i>autre" in texte_pdf(r.content)


# ---------- Import PDF de notes ----------

def test_import_pdf_texte(client):
    octets = (RAW_ANCIENS / "devis_Pasquier_3.pdf").read_bytes()
    r = client.post("/notes/importer-pdf", content=octets, headers={"Content-Type": "application/pdf"})
    assert r.status_code == 200
    d = r.json()
    assert d["pages"] == 1 and "DEVIS" in d["texte"] and not d["tronque"]


def test_import_refuse_un_non_pdf(client):
    r = client.post("/notes/importer-pdf", content=b"MZ ceci n'est pas un pdf", headers={"Content-Type": "application/pdf"})
    assert r.status_code == 415


def test_import_refuse_vide_et_trop_gros(client):
    assert client.post("/notes/importer-pdf", content=b"").status_code == 400
    gros = b"%PDF-1.4\n" + b"0" * (5 * 1024 * 1024 + 1)
    assert client.post("/notes/importer-pdf", content=gros).status_code == 413


def test_import_pdf_abime_422(client):
    r = client.post("/notes/importer-pdf", content=b"%PDF-1.4\nce fichier est tronque")
    assert r.status_code == 422


def test_import_pdf_sans_texte_422(client):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.rect(50, 50, 200, 200, fill=1)  # une page sans aucun texte, comme un scan
    c.save()
    r = client.post("/notes/importer-pdf", content=buf.getvalue())
    assert r.status_code == 422 and "scan" in r.json()["detail"]


def test_import_tronque_a_5000_caracteres(client):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(120):
        c.drawString(40, 800 - (i % 60) * 12, f"ligne {i} " + "mot " * 15)
        if i % 60 == 59:
            c.showPage()
    c.save()
    r = client.post("/notes/importer-pdf", content=buf.getvalue()).json()
    assert len(r["texte"]) <= 5000 and r["tronque"] is True
