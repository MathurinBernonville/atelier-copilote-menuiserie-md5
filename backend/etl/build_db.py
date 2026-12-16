"""Construit backend/copilote.db depuis data/raw. Rejouable : `python -m etl.build_db`."""
import csv
import json
import re
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, db, rules  # noqa: E402
from app import extraction  # noqa: E402
from etl import anciens_devis, planning  # noqa: E402
from etl.clean_devis import clean  # noqa: E402
from etl.quote_graph import add_quotes_to_graph  # noqa: E402


def num(v):
    """'1 470,00 €' / '2,5 h' / '1,30' / '8' -> float."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v)).replace(",", ".")
    return float(s) if s else None


def lire(ws):
    rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
    return rows[0], rows[1:]


def build():
    if config.DB_PATH.exists():
        config.DB_PATH.unlink()
    con = db.connect()
    db.init(con)
    wb = openpyxl.load_workbook(config.RAW / "referentiels.xlsx", data_only=True)

    _, acc = lire(wb["Accords_Fournisseurs"])
    for f, actif, remise, fin, _n in acc:
        con.execute("INSERT INTO fournisseurs VALUES(?,?,?,?)", (f, int(actif == "Oui"), num(remise), fin))
    _, prod = lire(wb["Grille_Tarifs_Fournisseurs"])
    for p in prod:
        if not con.execute("SELECT 1 FROM fournisseurs WHERE nom=?", (p[2],)).fetchone():
            con.execute("INSERT INTO fournisseurs VALUES(?,?,?,?)", (p[2], 0, None, None))  # fabrication interne
        con.execute("INSERT INTO produits VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                    (p[0], p[1], p[2], p[3], p[4], num(p[5]), num(p[6]), num(p[7]), num(p[8]), num(p[9]),
                     num(p[10]), p[11]))
    # Sw relevé hors du référentiel (devis exemple) : fichier séparé, source citée, jamais deviné.
    comp = config.RAW / "complements_produits.csv"
    if comp.exists():
        for r in csv.DictReader(comp.open(encoding="utf-8"), delimiter=";"):
            con.execute("UPDATE produits SET sw=?, source_sw=? WHERE ref=?", (num(r["sw"]), r["source"], r["ref"]))
    _, reg = lire(wb["Regles_RGE_2026"])
    for r in reg:
        con.execute("INSERT INTO regles VALUES(?,?,?,?,?,?,?,?)",
                    (r[0], r[1], r[2], r[3], num(r[4]), num(r[5]), r[6], r[7]))

    for d in clean(config.RAW / "suivi_devis.xlsx"):
        con.execute("INSERT INTO devis VALUES(:id,:date,:client,:ville,:objet,:montant,:tva_annoncee,"
                    ":rge_annonce,:statut,:relance,:remarque,:anomalies,:ligne_source)", d)
    for p in planning.charger(config.RAW / "planning_poses.xlsx"):
        con.execute("INSERT INTO planning(semaine,jour,equipe,client,adresse,ouvrage,h_prevues,h_reelles,note,ligne_source) "
                    "VALUES(:semaine,:jour,:equipe,:client,:adresse,:ouvrage,:h_prevues,:h_reelles,:note,:ligne_source)", p)
    produits = {r["ref"]: dict(r) for r in con.execute("SELECT * FROM produits")}
    for d in anciens_devis.charger(config.RAW / "anciens_devis"):
        d["anomalies"] += anciens_devis.comparer_prix(d, produits, extraction.reconnaitre)
        con.execute("INSERT INTO anciens_devis VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (d["fichier"], d["numero"], d["client"], d["ville"], d["total_ht"], d["taux_tva"], d["tva"], d["ttc"],
                     None if d["attestation"] is None else int(d["attestation"]), json.dumps(d["lignes"], ensure_ascii=False),
                     "; ".join(d["anomalies"]) or None))
    build_graph(con)
    add_quotes_to_graph(con)
    con.commit()
    return con


def build_graph(con):
    """Rend explicites les liens produit -> fournisseur -> accord et produit -> règle -> TVA."""
    def node(id_, type_, label, **props):
        con.execute("INSERT OR IGNORE INTO graph_nodes VALUES(?,?,?,?)", (id_, type_, label, json.dumps(props)))

    def edge(s, rel, d, **props):
        con.execute("INSERT INTO graph_edges VALUES(?,?,?,?)", (s, rel, d, json.dumps(props)))

    regles = {r["code"]: dict(r) for r in con.execute("SELECT * FROM regles")}
    for r in regles.values():
        node(r["code"], "Regle", r["code"], source=r["source_reglementaire"])
        node(f"TVA-{r['taux_tva']}", "TauxTVA", f"{r['taux_tva']} %")
        edge(r["code"], "APPLIQUE_TAUX", f"TVA-{r['taux_tva']}")
    for f in con.execute("SELECT * FROM fournisseurs"):
        node(f["nom"], "Fournisseur", f["nom"])
        if f["date_fin_accord"]:
            aid = f"ACCORD-{f['nom']}"
            node(aid, "Accord", f"Accord {f['nom']}", actif=bool(f["accord_actif"]),
                 remise_pct=f["remise_pct"], fin=f["date_fin_accord"])
            edge(f["nom"], "A_ACCORD", aid)
    for p in con.execute("SELECT * FROM produits"):
        node(p["ref"], "Produit", p["designation"], categorie=p["categorie"])
        edge(p["ref"], "FOURNI_PAR", p["fournisseur"])
        d = rules.decider_tva(dict(p), age_logement_ans=10, regles={k: {"source_reglementaire": v["source_reglementaire"]} for k, v in regles.items()})
        edge(p["ref"], "RELEVE_DE", d.regle, condition="logement de plus de 2 ans",
             verifications=d.verifications, explication=d.explication)


if __name__ == "__main__":
    c = build()
    for t in ("fournisseurs", "produits", "regles", "devis", "planning", "anciens_devis", "graph_nodes", "graph_edges"):
        print(t, c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
