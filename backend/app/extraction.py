"""Extraction d'une note de chantier en brouillon de fiche de pré-devis.

Version par règles, sans LLM : elle tourne partout, gratuitement, et son comportement se teste.
Le point d'entrée est `extraire(texte, ...)` ; un extracteur LLM pourra le remplacer plus tard en
renvoyant la même structure. Dans tous les cas, l'extraction ne produit qu'un brouillon : le chiffrage
reste déterministe (chiffrage.py) et Bruno valide la fiche avant tout prix.

Principes :
 - ce qui n'est pas dans la note n'est pas inventé : une donnée absente devient un point à vérifier ;
 - une correspondance produit est « exacte », « approchante » (substitution à confirmer) ou
   « hors référentiel » (non chiffrée, signalée) ;
 - une décision qui change le prix (dépose totale, majoration d'accès) est affichée et modifiable.
"""
import re
import unicodedata
from datetime import date

MOIS = "janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre"
SEGMENT = re.compile(r"\s*(?:,|;|\+|\bet puis\b)\s*")
QUANTITE = re.compile(r"(?:^|[\s(])(\d{1,3})\s*(?:x\s*)?(?=(?:fen|vr\b|volet|baie|porte|pe\b))")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _dims(texte: str):
    m = re.search(r"(\d{2,3})\s*[x×]\s*(\d{2,3})", texte)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _standard(produit: dict):
    return _dims(produit.get("dimensions") or "")


def _res(ref, niveau, alertes=(), libelle=None):
    return {"produit": ref, "niveau": niveau, "alertes": list(alertes), "libelle": libelle}


def reconnaitre(segment: str, produits: dict):
    """Associe un morceau de phrase à un produit du référentiel. None si aucun ouvrage n'est cité."""
    s = norm(segment)
    mat_pvc, mat_alu, mat_bois = "pvc" in s, bool(re.search(r"\balu", s)), bool(re.search(r"\bbois|chene|meleze", s))
    un_vantail = bool(re.search(r"\b1\s*v\b|1 vantail|oscillo", s))

    if re.search(r"\bvolets?\s+roulants?\b|\bvr\b", s):
        if "solaire" in s:
            return _res("VR-SOLAIRE-BUB-08", "exact")
        if re.search(r"elec|motoris|somfy|radio", s):
            return _res("VR-ELEC-SOMFY-09", "exact")
        return _res("VR-ELEC-SOMFY-09", "approchante",
                    ["Type de volet roulant non précisé : version électrique retenue, la version solaire existe."])
    if "volet" in s:
        return _res(None, "hors_referentiel", ["Absent du référentiel, non chiffré."],
                    "Volet battant bois")
    if re.search(r"porte[- ]?fen", s):
        al = [] if mat_pvc or not (mat_alu or mat_bois) else ["Le référentiel ne propose la porte-fenêtre qu'en PVC."]
        return _res("PVC-PORTE-FEN-05", "approchante" if al else "exact", al)
    if re.search(r"\bporte|\bpe\b", s):
        al = ["« PE » lu comme porte d'entrée."] if re.search(r"\bpe\b", s) and "porte" not in s else []
        if mat_bois and not mat_alu:
            return _res("BOIS-PORTE-MASSIF-07", "exact", al)
        if not mat_alu:
            al.append("Matière de la porte non précisée : version alu retenue.")
        return _res("KL-PORTE-ALU-03", "approchante" if not mat_alu else "exact", al)
    if "baie" in s:
        ref = "KL-BAIE-GALAND-14" if "galandage" in s else "KL-BAIE-ALU-02"
        al = []
        m = re.search(r"baie\s+(\d{3})\b", s)
        std = _standard(produits.get(ref, {})) if produits else None
        if m and std and abs(int(m.group(1)) - std[0]) > 10:
            al.append(f"Largeur annoncée {m.group(1)} cm, le produit standard fait {std[0]} x {std[1]} cm : "
                      "prix sur mesure à confirmer.")
        return _res(ref, "exact", al)
    if re.search(r"\bfen(?:etres?)?\b", s):
        if "cintr" in s:
            return _res(None, "hors_referentiel", ["Hors référentiel, à demander au fournisseur."],
                        "Fenêtre cintrée")
        if mat_pvc:
            ref, al = ("PVC-OSCILLO-015" if un_vantail else "PVC-FEN-CONF-04"), []
        elif mat_alu:
            ref = "KL-FEN-ALU-01"
            al = ["Le référentiel ne propose que la fenêtre alu à 2 vantaux : 1 vantail demandé, prix à confirmer."] \
                if un_vantail else []
        elif mat_bois:
            ref = "BOIS-FEN-CHENE-06"
            al = ["Essence non précisée : chêne retenu, le mélèze existe aussi."]
        else:
            return _res(None, "hors_referentiel", ["Matériau non précisé : non chiffrée."], "Fenêtre")
        dem, std = _dims(s), _standard(produits.get(ref, {})) if produits else None
        if dem and std and (abs(dem[0] - std[0]) >= 10 or abs(dem[1] - std[1]) >= 10):
            al.append(f"Dimensions annoncées {dem[0]} x {dem[1]} cm, standard {std[0]} x {std[1]} cm : "
                      "prix sur mesure à confirmer.")
        return _res(ref, "approchante" if (un_vantail and mat_alu) or mat_bois else "exact", al)
    return None


def _client(texte: str, connus: list[str]):
    premiere = next((l for l in texte.splitlines() if l.strip() and not l.startswith("[")), "")
    m = re.match(r"\s*(?:visite\s+)?((?:SCI\s+|M\.\s+|Mme\s+)?[A-ZÉÈ][\wéèïô'-]+)", premiere)
    if not m:
        return None, None
    brut = m.group(1).strip()
    cle = norm(brut.split()[-1])
    for c in connus:
        if cle in norm(c):
            return c, brut
    return None, brut


def extraire(texte: str, produits: dict, clients_connus: list[str], reference: date) -> dict:
    corps = "\n".join(l for l in texte.splitlines() if l.strip() and not l.strip().startswith("[DONNÉES FICTIVES"))
    t = norm(corps)
    points: list[dict] = []
    infos: list[str] = []

    def point(gravite, message):
        if not any(p["message"] == message for p in points):
            points.append({"gravite": gravite, "message": message})

    # --- Client ---
    client, brut = _client(corps, clients_connus)
    if client is None and brut:
        point("a_confirmer", f"Client « {brut} » non retrouvé dans le suivi : à rattacher à un client connu.")
    if m := re.search(r"visite\b.*?(\d{1,2}/\d{1,2})", norm(corps.splitlines()[0]) if corps else ""):
        infos.append(f"Visite du {m.group(1)}.")

    # --- Logement ---
    age = None
    if m := re.search(r"(?:maison|appart\w*|immeuble|logement|construit\w*)\D{0,15}((?:19|20)\d\d)\b", t):
        age = reference.year - int(m.group(1))
        infos.append(f"Année de construction {m.group(1)} : logement de {age} ans au {reference.year}.")
    elif m := re.search(r"(?:maison|appart\w*|logement)\D{0,15}(\d{1,3})\s*ans", t):
        age = int(m.group(1))
    else:
        point("a_confirmer", "Âge du logement absent de la note : les taux de TVA resteront provisoires.")

    # --- Accès et dépose : ce qui change le temps de pose ---
    etage = False
    if re.search(r"sans\s+asc", t):
        etage = True
        if not re.search(r"\d\s*(?:e|er|eme)?\s*etage", t):
            point("a_confirmer", "« Sans ascenseur » sans étage précisé : majoration d'accès retenue, à confirmer.")
    if re.search(r"acces[^\n.]*?(etroit|difficile)", t):
        point("a_confirmer", "Accès étroit signalé : la majoration d'accès (+15 %) n'est pas appliquée d'office, "
                             "elle vise les étages sans ascenseur ou la manutention lourde. À décider par Bruno.")
    depose = bool(re.search(r"depose\s+(ok|totale|complete)|remplace\w*\s+(?:l')?ancienn?e?\s+(?:fenetre\s+)?(bois|acier)", t))
    if depose:
        point("a_confirmer", "Dépose totale de l'ancien dormant retenue (+25 % de temps de pose) d'après la note : à confirmer.")
    centre = bool(re.search(r"hyper.?centre|zone abf|centre pieton", t))

    # --- Autres informations utiles au devis ---
    if m := re.search(r"budget\D{0,12}?(\d{3,6})", t):
        infos.append(f"Budget annoncé par le client : {int(m.group(1)):,} €.".replace(",", " "))
        budget = int(m.group(1))
    else:
        budget = None
    if m := re.search(rf"fin ({MOIS})", t):
        infos.append(f"Délai souhaité : fin {m.group(1)}.")
    if m := re.search(r"facturer en (\d) fois", t):
        infos.append(f"Facturation demandée en {m.group(1)} fois.")
    if re.search(r"local (?:commercial|pro\w*)", t):
        point("bloquant", "Local commercial dans l'immeuble : TVA à 20 % sur cette partie. Le chiffrage actuel applique un seul "
                          "régime par fiche : établir une fiche séparée pour le local commercial.")
    if m := re.search(r"(\d+)\s+logements", t):
        infos.append(f"{m.group(1)} logements concernés.")
    for lg in corps.splitlines():
        n = norm(lg)
        if "???" in lg or re.search(r"contact|numero perdu", n):
            point("info", f"À compléter : « {lg.strip()} ».")
        if re.search(r"tva", n) and "local" not in n:
            point("info", f"La note parle de TVA (« {lg.strip()} ») : le taux est calculé par les règles, pas repris de la note.")
        if "demander" in n and not re.search(r"cintr", n):
            point("info", f"À demander : « {lg.strip()} ».")

    # --- Ouvrages ---
    morceaux: list[str] = []
    for lg in corps.splitlines():
        for seg in SEGMENT.split(lg):
            if re.match(r"\s*dont\b", norm(seg)) and morceaux:
                morceaux[-1] += " " + seg
            elif seg.strip():
                morceaux.append(seg)
    items = []
    for seg in morceaux:
        seg = seg.strip(' "«»')
        n = norm(seg)
        principal = re.split(r"\bdont\b", seg, flags=re.I)[0]
        r = reconnaitre(principal, produits)
        if r is None:
            continue
        m = QUANTITE.search(" " + norm(principal))
        q = int(m.group(1)) if m else 1
        alertes = list(r["alertes"])
        if not m and re.search(r"\b(volets|fenetres|portes|baies)\b", n):
            alertes.append("Quantité non précisée : 1 retenu.")
        # « dont N cintrée » : ces fenêtres sortent de la ligne principale.
        if (c := re.search(r"dont\s+(\d+)\s+cintr", n)) and r["produit"]:
            nb = int(c.group(1))
            q -= nb
            items.append({"texte": f"{nb} fenêtre cintrée", "produit": None, "designation": "Fenêtre cintrée",
                          "quantite": nb, "niveau": "hors_referentiel",
                          "alertes": ["Hors référentiel, à demander au fournisseur. La note cite « kpro », "
                                      "mais les fenêtres PVC du référentiel viennent de Deceuninck."]})
        items.append({"texte": seg.strip(), "produit": r["produit"],
                      "designation": produits[r["produit"]]["designation"] if r["produit"] in produits else r["libelle"],
                      "quantite": q, "niveau": r["niveau"], "alertes": alertes})

    for seg in morceaux:
        if re.search(r"plus tard|on verra", norm(seg)):
            extrait = seg.strip(' "')
            point("a_confirmer", f"Partie reportée par le client : « {extrait} ».")
    for it in items:
        for k, a in enumerate(it["alertes"]):
            g = ("bloquant" if k == 0 else "info") if it["niveau"] == "hors_referentiel" else "a_confirmer"
            point(g, f"{it['designation']} : {a}")

    regroupees: dict[str, int] = {}
    for it in items:
        if it["produit"] and it["quantite"] > 0:
            regroupees[it["produit"]] = regroupees.get(it["produit"], 0) + it["quantite"]
    fiche = {"client": client or brut, "age_logement_ans": age, "local_pro": False, "depose_totale": depose,
             "etage_sans_ascenseur": etage, "hyper_centre": centre,
             "lignes": [{"produit": p, "quantite": q} for p, q in regroupees.items()]} if regroupees else None
    if not items:
        point("bloquant", "Aucun ouvrage reconnu dans la note : rien à chiffrer.")
    non_chiffres = [i for i in items if i["produit"] is None]
    ordre = {"bloquant": 0, "a_confirmer": 1, "info": 2}
    points.sort(key=lambda p: ordre[p["gravite"]])
    return {"mode": "regles", "statut": "brouillon_a_valider", "validation_humaine_requise": True,
            "client_reconnu": client, "fiche": fiche, "lignes_extraites": items,
            "ouvrages_non_chiffres": len(non_chiffres), "budget_max": budget,
            "informations": infos, "points_a_verifier": points}
