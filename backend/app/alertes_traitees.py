"""Suivi du traitement des alertes : Bruno note qu'une alerte est traitée, avec un commentaire.

L'alerte reste calculée depuis les données sources ; ici on ne garde que la décision de la masquer.
Stocké dans le même fichier SQLite que les devis validés, donc non effacé par `build_db`.
"""
import sqlite3
from datetime import date

from . import config

SCHEMA = """CREATE TABLE IF NOT EXISTS alertes_traitees(
  cle TEXT PRIMARY KEY, type TEXT, cible TEXT, commentaire TEXT, date_traitement TEXT, par TEXT)"""


def cle(type_: str, cible: str) -> str:
    return f"{type_}|{cible}"


def _connect():
    con = sqlite3.connect(config.VALIDES_PATH, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    return con


def toutes() -> dict[str, dict]:
    con = _connect()
    try:
        return {r["cle"]: dict(r) for r in con.execute("SELECT * FROM alertes_traitees")}
    finally:
        con.close()


def marquer(type_: str, cible: str, commentaire: str, jour: date, par: str = "Bruno") -> dict:
    con = _connect()
    try:
        con.execute("INSERT OR REPLACE INTO alertes_traitees VALUES(?,?,?,?,?,?)",
                    (cle(type_, cible), type_, cible, commentaire, jour.isoformat(), par))
        return dict(con.execute("SELECT * FROM alertes_traitees WHERE cle=?", (cle(type_, cible),)).fetchone())
    finally:
        con.close()


def rouvrir(type_: str, cible: str) -> bool:
    con = _connect()
    try:
        return con.execute("DELETE FROM alertes_traitees WHERE cle=?", (cle(type_, cible),)).rowcount > 0
    finally:
        con.close()
