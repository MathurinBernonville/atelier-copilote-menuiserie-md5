"""Lecture et contrôle des anciens devis PDF de Bruno (mise en page changeante, TVA parfois incohérente).

Chaque contrôle est arithmétique ou documentaire : rien n'est deviné. Les anomalies sont listées en clair.
"""
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pypdf


def _nombre(s):
    return Decimal(re.sub(r"[^\d.]", "", s.replace(",", ".").replace(" ", "").replace(" ", "")) or "0")


def _m(x):
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def lire(chemin: Path) -> dict:
    texte = "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(str(chemin)).pages)
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    d = {"fichier": chemin.name, "numero": None, "client": None, "ville": None, "lignes": [], "pose": None,
         "pose_floue": False, "total_ht": None, "taux_tva": None, "tva": None, "ttc": None,
         "attestation": None, "anomalies": []}
    for i, l in enumerate(lignes):
        if m := re.search(r"DEVIS n°\s*(\S+)", l):
            d["numero"] = m.group(1)
        elif m := re.match(r"Client\s*:\s*(.+)", l):
            d["client"] = m.group(1).strip()
            d["ville"] = lignes[i + 1] if i + 1 < len(lignes) else None
        elif m := re.match(r"(\d+)\s*x\s*(.+)", l):
            reste = m.group(2).strip()
            mm = re.match(r"^(.+?)\s+(\d{1,3}(?:[\s\xa0\u202f]\d{3})*[.,]\d{2}|\d+[.,]\d{2})\s*€$", reste)
            if mm:
                desig, montant = mm.group(1).strip(), mm.group(2)
            else:
                desig = reste
                montant = lignes[i + 1] if i + 1 < len(lignes) else ""
            d["lignes"].append({"quantite": int(m.group(1)), "designation": desig,
                                "montant": float(_nombre(montant))})
        elif l.lower().startswith("pose"):
            suivant = lignes[i + 1] if i + 1 < len(lignes) else ""
            if "?" in l or suivant.strip() == "-":
                d["pose_floue"] = True
            else:
                d["pose"] = float(_nombre(suivant if not re.search(r"\d", l) else l))
        elif m := re.match(r"Total HT\s*([\d.\s,]+)", l):
            d["total_ht"] = float(_nombre(m.group(1)))
        elif m := re.match(r"TVA\s*([\d.,]+)\s*%\s*([\d.\s,]+)", l):
            d["taux_tva"], d["tva"] = float(m.group(1).replace(",", ".")), float(_nombre(m.group(2)))
        elif m := re.match(r"TTC\s*([\d.\s,]+)", l):
            d["ttc"] = float(_nombre(m.group(1)))
        elif "attestation" in l.lower():
            d["attestation"] = "NON FOURNIE" not in l.upper()
    d["anomalies"] = controler(d)
    return d


def controler(d: dict) -> list[str]:
    out = []
    if d["total_ht"] is not None:
        somme = sum(Decimal(str(l["montant"])) for l in d["lignes"]) + Decimal(str(d["pose"] or 0))
        if d["pose_floue"]:
            out.append("Pose : « Pose incluse ? » sans montant, le total HT ne permet pas de savoir si elle est comptée.")
        elif _m(somme) != _m(d["total_ht"]):
            out.append(f"Total HT annoncé {d['total_ht']:.2f} € mais lignes + pose = {_m(somme)} €.")
    if d["total_ht"] is not None and d["taux_tva"] is not None and d["tva"] is not None:
        attendue = _m(Decimal(str(d["total_ht"])) * Decimal(str(d["taux_tva"])) / 100)
        if abs(attendue - _m(d["tva"])) > Decimal("0.01"):
            out.append(f"TVA annoncée {d['tva']:.2f} € mais {d['taux_tva']} % de {d['total_ht']:.2f} € = {attendue} €.")
        if d["ttc"] is not None and abs(_m(Decimal(str(d["total_ht"])) + Decimal(str(d["tva"]))) - _m(d["ttc"])) > Decimal("0.01"):
            out.append("TTC différent de HT + TVA.")
    if d["taux_tva"] == 5.5 and d["attestation"] is False:
        out.append("TVA à 5,5 % sans attestation de TVA réduite : le taux n'est pas justifiable en cas de contrôle.")
    if d["taux_tva"] == 5.5 and any("battant bois" in l["designation"].lower() for l in d["lignes"]):
        out.append("Volet battant bois à 5,5 % : la règle RGE-VOLET-04 exige un ΔR > 0,22, non documenté pour ce produit.")
    if d["taux_tva"] is not None and d["taux_tva"] not in (5.5, 10.0, 20.0):
        out.append(f"Taux de TVA inhabituel : {d['taux_tva']} %.")
    return out


def charger(dossier: Path) -> list[dict]:
    return [lire(p) for p in sorted(dossier.glob("*.pdf"))]


def comparer_prix(d: dict, produits: dict, reconnaitre) -> list[str]:
    """Compare le prix unitaire facturé au prix de vente du référentiel (écart > 5 %)."""
    out = []
    for l in d["lignes"]:
        r = reconnaitre(l["designation"], produits)
        if not r or not r["produit"] or r["niveau"] != "exact":
            continue
        ref = produits[r["produit"]]
        unitaire = l["montant"] / l["quantite"]
        ecart = 100 * (unitaire - ref["prix_vente_ht"]) / ref["prix_vente_ht"]
        if abs(ecart) > 5:
            out.append(f"{l['designation']} : {unitaire:.2f} € l'unité contre {ref['prix_vente_ht']:.2f} € au référentiel "
                       f"({ecart:+.0f} %).")
    return out
