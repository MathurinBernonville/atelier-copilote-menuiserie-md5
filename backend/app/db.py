import sqlite3
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS fournisseurs(nom TEXT PRIMARY KEY, accord_actif INTEGER, remise_pct REAL,
  date_fin_accord TEXT);
CREATE TABLE IF NOT EXISTS produits(ref TEXT PRIMARY KEY, categorie TEXT, fournisseur TEXT REFERENCES fournisseurs(nom),
  designation TEXT, dimensions TEXT, prix_achat_ht REAL, coef_marge REAL, prix_vente_ht REAL,
  temps_pose_h REAL, taux_horaire_ht REAL, coef_uw_thermique REAL, source_catalogue TEXT, sw REAL, source_sw TEXT);
CREATE TABLE IF NOT EXISTS regles(code TEXT PRIMARY KEY, categorie TEXT, condition TEXT, seuil TEXT,
  taux_tva REAL, majoration_pose_pct REAL, mention TEXT, source_reglementaire TEXT);
CREATE TABLE IF NOT EXISTS devis(id TEXT PRIMARY KEY, date TEXT, client TEXT, ville TEXT, objet TEXT,
  montant REAL, tva_annoncee REAL, rge_annonce INTEGER, statut TEXT, relance TEXT, remarque TEXT,
  anomalies TEXT, ligne_source INTEGER);
CREATE TABLE IF NOT EXISTS planning(id INTEGER PRIMARY KEY AUTOINCREMENT, semaine TEXT, jour TEXT, equipe TEXT,
  client TEXT, adresse TEXT, ouvrage TEXT, h_prevues REAL, h_reelles REAL, note TEXT, ligne_source INTEGER);
CREATE TABLE IF NOT EXISTS anciens_devis(fichier TEXT PRIMARY KEY, numero TEXT, client TEXT, ville TEXT, total_ht REAL,
  taux_tva REAL, tva REAL, ttc REAL, attestation INTEGER, lignes TEXT, anomalies TEXT);
CREATE TABLE IF NOT EXISTS graph_nodes(id TEXT PRIMARY KEY, type TEXT, label TEXT, props TEXT);
CREATE TABLE IF NOT EXISTS graph_edges(src TEXT, rel TEXT, dst TEXT, props TEXT);
"""


def connect():
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init(con):
    con.executescript(SCHEMA)
