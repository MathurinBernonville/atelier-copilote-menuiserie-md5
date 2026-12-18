"""Devis validés par Bruno. Un devis n'existe ici qu'après validation, et ne change plus ensuite.

Le chiffrage est recalculé par le serveur au moment de la validation (jamais repris du navigateur),
puis figé tel quel : le PDF téléchargé reprend exactement ce qui a été validé.
"""
import json
import sqlite3
from datetime import date

from . import config

SCHEMA = """CREATE TABLE IF NOT EXISTS devis_valides(
  numero TEXT PRIMARY KEY, client TEXT, valide_par TEXT, date_validation TEXT,
  total_ht REAL, total_tva REAL, total_ttc REAL, fiche TEXT, chiffrage TEXT, ouvrages_non_chiffres TEXT)"""


def _connect():
    con = sqlite3.connect(config.VALIDES_PATH, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    return con


def _record(r) -> dict:
    d = dict(r)
    for cle in ("fiche", "chiffrage", "ouvrages_non_chiffres"):
        d[cle] = json.loads(d[cle])
    return d


def valider(fiche: dict, chiffrage: dict, ouvrages_non_chiffres: list[str], valide_par: str, jour: date) -> dict:
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        prefixe = f"DEV-{jour.year}-{jour:%m%d}-"
        n = con.execute("SELECT COUNT(*) FROM devis_valides WHERE numero LIKE ?", (prefixe + "%",)).fetchone()[0]
        numero = f"{prefixe}{n + 1:03d}"
        con.execute("INSERT INTO devis_valides VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (numero, chiffrage.get("client"), valide_par, jour.isoformat(), chiffrage["total_ht"],
                     chiffrage["total_tva"], chiffrage["total_ttc"], json.dumps(fiche, ensure_ascii=False),
                     json.dumps(chiffrage, ensure_ascii=False), json.dumps(ouvrages_non_chiffres, ensure_ascii=False)))
        con.execute("COMMIT")
        return lire(numero)
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def lire(numero: str) -> dict | None:
    con = _connect()
    try:
        r = con.execute("SELECT * FROM devis_valides WHERE numero=?", (numero,)).fetchone()
        return _record(r) if r else None
    finally:
        con.close()


def lister() -> list[dict]:
    con = _connect()
    try:
        return [{k: r[k] for k in ("numero", "client", "valide_par", "date_validation", "total_ht", "total_ttc")}
                for r in con.execute("SELECT * FROM devis_valides ORDER BY numero DESC")]
    finally:
        con.close()
