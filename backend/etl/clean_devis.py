"""Nettoyage du suivi des devis de Bruno (xlsx en désordre) -> lignes propres.

Chaque décision d'interprétation est tracée dans la colonne `anomalies`.
"""
import re
from datetime import date, datetime

import openpyxl

ANNEE = 2026
STATUTS = {
    "signe": "signe", "signé": "signe", "ok": "signe",
    "envoyé": "envoye", "envoye": "envoye",
    "en attente": "en_attente", "relancé 2x": "relance",
    "perdu": "perdu", "à refaire": "a_refaire",
}
STATUTS_EN_COURS = ("envoye", "en_attente", "relance", "a_refaire")


def norm_id(raw):
    if not raw:
        return None
    s = str(raw).strip()
    m = re.fullmatch(r"(?:D2026-|D2026/|2026/|D)(\d{1,3})", s)
    return f"D2026-{int(m.group(1)):03d}" if m else None


def parse_montant(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.]", "", str(v).replace(" ", "").replace(" ", ""))
    return float(s.replace(",", ".")) if s else None


def parse_date(v):
    """Retourne (date, anomalie|None). Sans année, on suppose 2026."""
    if v is None:
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    s = str(v).strip()
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?", s)
    if not m:
        return None, f"date illisible: {s}"
    j, mo, a = int(m.group(1)), int(m.group(2)), m.group(3)
    note = None
    if a is None:
        a, note = ANNEE, "année supposée 2026"
    else:
        a = int(a)
        a = a + 2000 if a < 100 else a
    try:
        return date(a, mo, j), note
    except ValueError:
        return None, f"date invalide: {s}"


def parse_tva(v):
    """Taux annoncé par Bruno (info brute, pas la vérité : voir app/rules.py)."""
    if v is None or str(v).strip() in ("", "?"):
        return None, False
    s = str(v).replace("%", "").replace(",", ".").strip()
    rge = "RGE" in s.upper()
    m = re.search(r"\d+(?:\.\d+)?", s)
    return (float(m.group()) if m else None), rge


def clean(path):
    ws = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    out, vus = [], {}
    for i, r in enumerate(ws.iter_rows(min_row=3, values_only=True), start=3):
        if not any(r):
            continue
        num, d, client, ville, objet, montant, tva, statut, relance, rem = r[:10]
        anomalies = []
        id_ = norm_id(num)
        if id_ is None:
            anomalies.append(f"numéro non reconnu: {num}")
        dt, a = parse_date(d)
        if a:
            anomalies.append(a)
        if d is None:
            anomalies.append("date absente")
        taux, rge = parse_tva(tva)
        stat_brut = (str(statut).strip().lower() if statut else None)
        # Case vide = visite faite, devis pas encore fait (précisé par le groupe).
        stat = "a_chiffrer" if stat_brut is None else STATUTS.get(stat_brut, "inconnu")
        if stat_brut == "ok":
            anomalies.append("statut 'ok' interprété comme signé (à confirmer)")
        if stat == "inconnu":
            anomalies.append(f"statut non reconnu: {statut}")
        row = {
            "ligne_source": i, "id": id_, "date": dt.isoformat() if dt else None,
            "client": client.strip() if client else None,
            "ville": ville, "objet": objet, "montant": parse_montant(montant),
            "tva_annoncee": taux, "rge_annonce": int(rge), "statut": stat,
            "relance": relance, "remarque": rem, "anomalies": "; ".join(anomalies),
        }
        if id_ in vus:  # doublon : on garde la 1re ligne, on trace la 2e
            vus[id_]["anomalies"] = (vus[id_]["anomalies"] + "; " if vus[id_]["anomalies"] else "") \
                + f"doublon ligne {i}"
            continue
        if id_:
            vus[id_] = row
        out.append(row)
    return _unifier_clients(out)


def _unifier_clients(rows):
    """MME PASQUIER / Mme Pasquier -> une seule graphie (la plus fréquente non-MAJUSCULE)."""
    from collections import Counter
    variantes = {}
    for r in rows:
        if r["client"]:
            variantes.setdefault(r["client"].casefold(), Counter())[r["client"]] += 1
    canon = {k: sorted(c, key=lambda v: (v.isupper(), -c[v]))[0] for k, c in variantes.items()}
    for r in rows:
        if r["client"]:
            r["client"] = canon[r["client"].casefold()]
    return rows
