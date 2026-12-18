import hmac
import json
import os
import re
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import chiffrage, config, db, extraction, rules
from . import alertes_traitees, devis_pdf, devis_valides, graph_answer, llm_groq, llm_understanding, notes_pdf
from .schemas_predevis import ExtractionPreDevis
from etl.clean_devis import STATUTS_EN_COURS

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(config.ROOT / "backend" / ".env")

app = FastAPI(title="Atelier copilote Menuiserie MD5", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["*"])


class RequetePreDevis(BaseModel):
    texte_source: str


def aujourdhui() -> date:
    return date.fromisoformat(config.TODAY) if config.TODAY else date.today()


def q(sql, *a):
    con = db.connect()
    try:
        return [dict(r) for r in con.execute(sql, a)]
    finally:
        con.close()


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/produits")
def produits():
    return q("SELECT ref, designation, categorie, fournisseur FROM produits ORDER BY categorie, designation")


@app.get("/dashboard")
def dashboard():
    en_cours = ",".join(f"'{s}'" for s in STATUTS_EN_COURS)
    kpi = q(f"""SELECT COUNT(*) total,
        SUM(statut IN ({en_cours})) en_cours,
        SUM(statut='signe') signes, SUM(statut='perdu') perdus, SUM(statut='a_chiffrer') a_chiffrer,
        SUM(statut='inconnu') statut_inconnu
        FROM devis""")[0]
    decides = (kpi["signes"] or 0) + (kpi["perdus"] or 0)
    kpi["taux_signature_pct"] = round(100 * kpi["signes"] / decides, 1) if decides else None
    kpi["note_taux"] = "signés / (signés + perdus) ; les visites à chiffrer sont exclues"
    mois = q(f"""SELECT substr(date,1,7) mois, SUM(montant) montant FROM devis
        WHERE statut IN ('signe',{en_cours}) AND date IS NOT NULL GROUP BY 1 ORDER BY 1""")
    return {"kpi": kpi, "ca_previsionnel_par_mois": mois,
            "avertissement": "Montants HT/TTC non précisés dans le suivi de Bruno."}


@app.get("/devis")
def liste_devis(statut: str | None = None, limit: int = Query(100, le=500)):
    if statut:
        return q("SELECT * FROM devis WHERE statut=? ORDER BY date DESC LIMIT ?", statut, limit)
    return q("SELECT * FROM devis ORDER BY date DESC LIMIT ?", limit)


def calculer_alertes():
    t = aujourdhui()
    out = []
    for f in q("SELECT * FROM fournisseurs WHERE date_fin_accord IS NOT NULL"):
        fin = date.fromisoformat(f["date_fin_accord"])
        if not f["accord_actif"]:
            out.append({"type": "accord_expire", "gravite": "haute", "cible": f["nom"], "date_fin": fin.isoformat(),
                        "jours": (fin - t).days, "message": f"Accord {f['nom']} expiré depuis le {fin}."})
        elif fin - t <= timedelta(days=30):
            out.append({"type": "accord_bientot_expire", "gravite": "moyenne", "cible": f["nom"],
                        "date_fin": fin.isoformat(), "jours": (fin - t).days, "message": f"Accord {f['nom']} se termine le {fin} (dans {(fin - t).days} j)."})
    for d in q("SELECT id,client,date,statut FROM devis WHERE statut IN ('envoye','en_attente','relance') "
               "AND date IS NOT NULL"):
        age = (t - date.fromisoformat(d["date"])).days
        if age > 10:
            out.append({"type": "devis_sans_reponse", "gravite": "moyenne", "cible": d["id"],
                        "client": d["client"], "jours": age, "message": f"Devis {d['id']} ({d['client']}) sans réponse depuis {age} jours."})
    for d in q("SELECT numero, client, taux_tva, attestation FROM anciens_devis"):
        if d["taux_tva"] == 5.5 and d["attestation"] == 0:
            out.append({"type": "devis_sans_attestation", "gravite": "haute", "cible": d["numero"], "client": d["client"],
                        "message": f"Devis {d['numero']} ({d['client']}) à 5,5 % sans attestation de TVA réduite."})
    for o in ecarts_planning()["par_ouvrage"]:
        if o["ecart_pct"] > 10:
            ec = str(o["ecart_pct"]).replace(".", ",")
            out.append({"type": "heures_pose_depassees", "gravite": "moyenne", "cible": o["ouvrage"],
                        "ecart_pct": o["ecart_pct"], "poses": o["poses"],
                        "message": f"{o['ouvrage']} : {o['h_reelles']:g} h réelles pour {o['h_prevues']:g} h prévues "
                                   f"(+{ec} % sur {o['poses']} poses)."})
    return t, out


TYPES_ALERTE = {"accord_expire", "accord_bientot_expire", "devis_sans_reponse", "devis_sans_attestation",
                "heures_pose_depassees"}


@app.get("/alertes")
def alertes():
    """Alertes à traiter, plus la liste de celles que Bruno a marquées comme traitées."""
    t, out = calculer_alertes()
    suivi = alertes_traitees.toutes()
    a_traiter, traitees = [], []
    for a in out:
        s = suivi.get(alertes_traitees.cle(a["type"], a["cible"]))
        (traitees if s else a_traiter).append({**a, "traitement": s} if s else a)
    return {"date_reference": t.isoformat(), "total": len(a_traiter), "alertes": a_traiter,
            "nb_traitees": len(traitees), "traitees": traitees}


class TraitementAlerte(BaseModel):
    type: str
    cible: str = Field(min_length=1, max_length=120)
    commentaire: str = Field(default="", max_length=300)


def _alerte_existante(t: TraitementAlerte):
    if t.type not in TYPES_ALERTE:
        raise HTTPException(422, f"Type d'alerte inconnu : {t.type}")
    _, out = calculer_alertes()
    if not any(a["type"] == t.type and a["cible"] == t.cible for a in out):
        raise HTTPException(404, "Cette alerte n'existe pas (ou plus).")


@app.post("/alertes/traiter")
def traiter_alerte(t: TraitementAlerte):
    _alerte_existante(t)
    return alertes_traitees.marquer(t.type, t.cible, t.commentaire.strip(), aujourdhui())


@app.post("/alertes/rouvrir")
def rouvrir_alerte(t: TraitementAlerte):
    if not alertes_traitees.rouvrir(t.type, t.cible):
        raise HTTPException(404, "Cette alerte n'était pas marquée comme traitée.")
    return {"rouverte": True}


def ecarts_planning():
    """Heures prévues et réelles des poses terminées, par ouvrage et par cause notée."""
    faites = q("SELECT * FROM planning WHERE h_reelles IS NOT NULL")

    def agreger(cle):
        g = {}
        for p in faites:
            x = g.setdefault(p[cle] or "Sans note", {"poses": 0, "h_prevues": 0, "h_reelles": 0, "en_depassement": 0})
            x["poses"] += 1
            x["h_prevues"] += p["h_prevues"]
            x["h_reelles"] += p["h_reelles"]
            x["en_depassement"] += p["h_reelles"] > p["h_prevues"]
        return sorted(({"ouvrage" if cle == "ouvrage" else "cause": k, **v,
                        "ecart_pct": round(100 * (v["h_reelles"] - v["h_prevues"]) / v["h_prevues"], 1)}
                       for k, v in g.items()), key=lambda x: -x["ecart_pct"])

    prev, reel = sum(p["h_prevues"] for p in faites), sum(p["h_reelles"] for p in faites)
    return {"poses_terminees": len(faites), "poses_a_venir": q("SELECT COUNT(*) n FROM planning WHERE h_reelles IS NULL")[0]["n"],
            "poses_en_depassement": sum(p["h_reelles"] > p["h_prevues"] for p in faites),
            "h_prevues": prev, "h_reelles": reel, "ecart_pct": round(100 * (reel - prev) / prev, 1) if prev else None,
            "par_ouvrage": agreger("ouvrage"), "par_cause": agreger("note")}


@app.get("/planning/ecarts")
def planning_ecarts():
    return ecarts_planning()


@app.get("/devis-anciens")
def devis_anciens():
    out = q("SELECT * FROM anciens_devis ORDER BY numero")
    for d in out:
        d["lignes"] = json.loads(d["lignes"])
        d["anomalies"] = d["anomalies"].split("; ") if d["anomalies"] else []
    return out


NOTES = config.RAW / "notes"


@app.get("/notes")
def liste_notes():
    out = []
    for f in sorted(NOTES.glob("*.txt")):
        lignes = [l for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("[")]
        out.append({"id": f.stem, "apercu": lignes[0] if lignes else "", "nb_lignes": len(lignes)})
    return out


@app.get("/notes/{note_id}")
def une_note(note_id: str):
    f = NOTES / f"{note_id}.txt"
    if not re.fullmatch(r"[\w-]+", note_id) or not f.exists():
        raise HTTPException(404, f"Note inconnue: {note_id}")
    return {"id": note_id, "texte": f.read_text(encoding="utf-8")}


class NoteChantier(BaseModel):
    texte: str = Field(min_length=3, max_length=5000)


@app.post("/pre-devis/extraire")
def extraire_note(note: NoteChantier, mode: str = "regles"):
    """Transforme une note de chantier en brouillon de fiche. Rien n'est chiffré ici, rien n'est validé."""
    if mode != "regles":
        raise HTTPException(501, "Seul l'extracteur par règles est branché. Un extracteur LLM peut le remplacer "
                                 "(même structure de sortie, voir app/extraction.py).")
    produits = {p["ref"]: p for p in q("SELECT * FROM produits")}
    clients = [r["client"] for r in q("SELECT client FROM devis WHERE client IS NOT NULL UNION "
                                      "SELECT client FROM planning WHERE client IS NOT NULL")]
    return extraction.extraire(note.texte, produits, clients, aujourdhui())


@app.post("/notes/importer-pdf")
async def importer_pdf(request: Request):
    """Lit le texte d'un PDF de notes (corps = le PDF). Le texte est ensuite relu puis analysé par l'utilisateur."""
    if int(request.headers.get("content-length") or 0) > notes_pdf.TAILLE_MAX:
        raise HTTPException(413, "PDF trop volumineux (5 Mo maximum).")
    data = await request.body()
    if not data:
        raise HTTPException(400, "Aucun fichier reçu.")
    if len(data) > notes_pdf.TAILLE_MAX:
        raise HTTPException(413, "PDF trop volumineux (5 Mo maximum).")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "Ce fichier n'est pas un PDF.")
    try:
        return notes_pdf.extraire_texte(data)
    except notes_pdf.PdfIllisible as e:
        raise HTTPException(422, str(e))


class DemandeValidation(BaseModel):
    fiche: chiffrage.FicheChantier
    avertissements_pris_en_compte: bool = False
    ouvrages_non_chiffres: list[str] = Field(default_factory=list, max_length=20)
    code: str | None = Field(default=None, max_length=100)


@app.get("/devis-valides/config")
def config_validation():
    return {"code_requis": bool(os.getenv("VALIDATION_CODE"))}


@app.post("/devis-valides")
def valider_devis(demande: DemandeValidation):
    """Bruno valide un devis. Le serveur recalcule le chiffrage : les montants ne viennent jamais du navigateur."""
    attendu = os.getenv("VALIDATION_CODE")
    if attendu and not hmac.compare_digest((demande.code or "").encode(), attendu.encode()):
        raise HTTPException(403, "Code de validation incorrect.")
    if demande.fiche.age_logement_ans is None:
        raise HTTPException(409, "Âge du logement requis : sans lui la TVA est provisoire, le devis ne peut pas être validé.")
    resultat = pre_devis(demande.fiche)
    if resultat["avertissements"] and not demande.avertissements_pris_en_compte:
        raise HTTPException(409, "Des points restent à vérifier : prenez-en connaissance avant de valider.")
    ouvrages = [o.strip()[:120] for o in demande.ouvrages_non_chiffres if o.strip()]
    return devis_valides.valider(demande.fiche.model_dump(), resultat, ouvrages, "Bruno", aujourdhui())


@app.get("/devis-valides")
def liste_devis_valides():
    return devis_valides.lister()


@app.get("/devis-valides/{numero}")
def un_devis_valide(numero: str):
    dv = devis_valides.lire(numero)
    if not dv:
        raise HTTPException(404, f"Devis validé inconnu : {numero}")
    return dv


@app.get("/devis-valides/{numero}/pdf")
def pdf_devis_valide(numero: str):
    """Le PDF n'existe que pour un devis validé."""
    dv = devis_valides.lire(numero)
    if not dv:
        raise HTTPException(404, f"Devis validé inconnu : {numero}")
    return Response(devis_pdf.generer(dv), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="Devis_{numero}.pdf"'})


@app.post("/predevis/extraire", response_model=ExtractionPreDevis)
def extraire_predevis(requete: RequetePreDevis):
    if not requete.texte_source.strip():
        raise HTTPException(400, "Le texte source est vide.")
    catalogue = q(
        "SELECT ref, designation, categorie, fournisseur "
        "FROM produits ORDER BY categorie, designation"
    )
    contexte_catalogue = "\n".join(
        f"- {p['ref']} : {p['designation']} ({p['categorie']}, {p['fournisseur']})"
        for p in catalogue
    )
    try:
        return llm_groq.extraire_donnees_predevis(requete.texte_source, contexte_catalogue)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"Erreur lors de l'extraction LLM : {e}")


@app.get("/referentiel/tva")
def tva(produit: str, age_logement_ans: float | None = None, local_pro: bool = False):
    p = q("SELECT * FROM produits WHERE ref=?", produit)
    if not p:
        raise HTTPException(404, f"Produit inconnu: {produit}")
    regles = {r["code"]: r for r in q("SELECT * FROM regles")}
    d = rules.decider_tva(p[0], age_logement_ans, local_pro, regles)
    return {"produit": produit, "taux_tva_pct": d.taux, "regle": d.regle, "explication": d.explication,
            "a_verifier": d.verifications, "source": d.source,
            "statut": "a_verifier" if d.verifications else "confirme"}


@app.post("/pre-devis/chiffrer")
def pre_devis(fiche: chiffrage.FicheChantier):
    """Chiffre une fiche de chantier. Ne renvoie qu'un brouillon : Bruno doit le valider."""
    produits = {p["ref"]: p for p in q("SELECT * FROM produits")}
    regles = {r["code"]: r for r in q("SELECT * FROM regles")}
    fournisseurs = {f["nom"]: f for f in q("SELECT * FROM fournisseurs")}
    try:
        return chiffrage.chiffrer(fiche, produits, regles, fournisseurs, aujourdhui())
    except KeyError as e:
        raise HTTPException(422, f"Produit inconnu: {e.args[0]}")


class QuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@app.post("/knowledge/question", response_model=graph_answer.Answer)
def knowledge_question(body: QuestionRequest):
    con = db.connect()
    try:
        return graph_answer.answer_question(con, body.question, aujourdhui(),
                                            llm_understanding.LlmSettings.from_env())
    finally:
        con.close()


@app.get("/referentiel/graphe/{noeud}")
def voisins(noeud: str):
    n = q("SELECT * FROM graph_nodes WHERE id=?", noeud)
    if not n:
        raise HTTPException(404, f"Noeud inconnu: {noeud}")
    return {"noeud": n[0],
            "sortants": q("SELECT rel,dst,props FROM graph_edges WHERE src=?", noeud),
            "entrants": q("SELECT src,rel,props FROM graph_edges WHERE dst=?", noeud)}


# Front statique servi par l'API (même origine : pas de CORS ni d'URL à configurer).
# Monté en dernier pour ne pas masquer les routes ci-dessus.
FRONT = config.ROOT / "frontend"
if FRONT.exists():
    app.mount("/", StaticFiles(directory=FRONT, html=True), name="front")