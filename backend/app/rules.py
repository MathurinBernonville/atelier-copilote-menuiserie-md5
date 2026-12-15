"""Moteur de règles TVA / RGE : explicite, testable, sans LLM.

Le LLM n'a pas le droit de décider d'un taux : il appelle ce module et explique.
"""
from dataclasses import dataclass, field

SEUILS = {  # code règle -> (catégorie produit, seuil, sens)
    "RGE-FEN-01": ("fenetre", 1.30, "<="),
    "RGE-BAIE-02": ("baie", 1.40, "<="),
    "RGE-PORTE-03": ("porte", 1.40, "<="),
    "RGE-VOLET-04": ("volet", 0.22, ">"),  # Delta R, pas un Uw
}


def famille(categorie: str, designation: str = "") -> str:
    c = categorie.lower()
    if "baie" in c:
        return "baie"
    if "porte" in c and "fen" not in designation.lower():
        return "porte"
    if "volet" in c:
        return "volet"
    if "agencement" in c:
        return "agencement"
    return "fenetre"  # fenêtres alu/pvc/bois + porte-fenêtre


@dataclass
class Decision:
    taux: float
    regle: str
    explication: str
    verifications: list = field(default_factory=list)  # ce qui manque pour conclure
    source: str = ""


def decider_tva(produit: dict, age_logement_ans: float | None, local_pro: bool = False,
                regles: dict | None = None) -> Decision:
    """produit: ligne de la table produits. regles: {code: ligne regles} pour citer la source."""
    regles = regles or {}
    src = lambda code: regles.get(code, {}).get("source_reglementaire", "")
    fam = famille(produit["categorie"], produit["designation"])

    if fam == "agencement" or local_pro or (age_logement_ans is not None and age_logement_ans <= 2):
        return Decision(20.0, "TVA-NEUF-AGENC-06",
                        "Agencement sur mesure, local professionnel ou logement de moins de 2 ans : taux normal.",
                        source=src("TVA-NEUF-AGENC-06"))
    manque = []
    if age_logement_ans is None:
        manque.append("âge du logement inconnu (il doit avoir plus de 2 ans)")
    code = {"fenetre": "RGE-FEN-01", "baie": "RGE-BAIE-02",
            "porte": "RGE-PORTE-03", "volet": "RGE-VOLET-04"}[fam]
    _, seuil, sens = SEUILS[code]
    val = produit["coef_uw_thermique"]
    ok = val is not None and (val <= seuil if sens == "<=" else val > seuil)
    if val is None:
        manque.append("performance thermique absente du référentiel")
    if ok:
        sw = produit.get("sw")
        if fam == "fenetre" and sw is None:
            manque.append("Sw >= 0,3 exigé par la règle mais absent du référentiel")
        nom = "Delta R" if fam == "volet" else "Uw"
        detail = f"{nom} = {val} {sens} {seuil}"
        if fam == "fenetre" and sw is not None:
            if sw < 0.3:
                return Decision(10.0, "TVA-RENO-STD-05",
                                f"{detail} mais Sw = {sw} < 0,3 : critère RGE non atteint, TVA rénovation à 10 %.",
                                manque, src("TVA-RENO-STD-05"))
            detail += f" et Sw = {sw} >= 0,3 ({produit.get('source_sw') or 'source non précisée'})"
        return Decision(5.5, code, f"{detail} : éligible RGE, TVA réduite à 5,5 %.", manque, src(code))
    return Decision(10.0, "TVA-RENO-STD-05",
                    f"Critère RGE non atteint (valeur {val}, seuil {sens} {seuil}) : TVA rénovation à 10 %.",
                    manque, src("TVA-RENO-STD-05"))
