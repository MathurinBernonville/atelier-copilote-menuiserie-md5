from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import chiffrage, config, db, rules
from etl.clean_devis import STATUTS_EN_COURS

app = FastAPI(title="Atelier copilote Menuiserie MD5", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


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
        SUM(statut='signe') signes, SUM(statut='perdu') perdus, SUM(statut='inconnu') statut_inconnu
        FROM devis""")[0]
    decides = (kpi["signes"] or 0) + (kpi["perdus"] or 0)
    kpi["taux_signature_pct"] = round(100 * kpi["signes"] / decides, 1) if decides else None
    kpi["note_taux"] = "signés / (signés + perdus) ; les devis sans statut sont exclus"
    mois = q(f"""SELECT substr(date,1,7) mois, SUM(montant) montant FROM devis
        WHERE statut IN ('signe',{en_cours}) AND date IS NOT NULL GROUP BY 1 ORDER BY 1""")
    return {"kpi": kpi, "ca_previsionnel_par_mois": mois,
            "avertissement": "Montants HT/TTC non précisés dans le suivi de Bruno."}


@app.get("/devis")
def liste_devis(statut: str | None = None, limit: int = Query(100, le=500)):
    if statut:
        return q("SELECT * FROM devis WHERE statut=? ORDER BY date DESC LIMIT ?", statut, limit)
    return q("SELECT * FROM devis ORDER BY date DESC LIMIT ?", limit)


@app.get("/alertes")
def alertes():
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
    return {"date_reference": t.isoformat(), "total": len(out), "alertes": out}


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
