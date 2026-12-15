"""Moteur de chiffrage d'un pré-devis : déterministe, sans LLM, entièrement testable.

Le LLM (étape suivante) ne fera que transformer des notes en `FicheChantier` ; il ne calcule rien.
Hypothèses à faire valider (listées dans `hypotheses`, renvoyées avec chaque résultat) :
 - la remise fournisseur réduit le prix d'ACHAT de Bruno (sa marge), pas le prix de vente client ;
 - les majorations de temps de pose se cumulent en additionnant leurs pourcentages ;
 - la pose est facturée au même taux de TVA que la fourniture de la ligne.
"""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field

from .rules import decider_tva

HYPOTHESES = [
    "La remise fournisseur réduit le prix d'achat de Bruno (marge), pas le prix de vente client.",
    "Les majorations de temps de pose se cumulent en additionnant leurs pourcentages.",
    "La pose est facturée au même taux de TVA que la fourniture de la ligne.",
]
CODES_MAJORATION = {"depose_totale": "MAJ-CHNT-DEPOSE-07", "etage_sans_ascenseur": "MAJ-CHNT-ACCES-08",
                    "hyper_centre": "MAJ-CHNT-CENTRE-09"}


class LigneDemandee(BaseModel):
    produit: str = Field(description="Référence produit du référentiel")
    quantite: int = Field(1, ge=1, le=500)


class FicheChantier(BaseModel):
    client: str | None = None
    age_logement_ans: float | None = Field(None, ge=0)
    local_pro: bool = False
    depose_totale: bool = False
    etage_sans_ascenseur: bool = False
    hyper_centre: bool = False
    lignes: list[LigneDemandee] = Field(min_length=1)


def _m(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _accord_valide(f: dict | None, jour: date) -> bool:
    return bool(f and f["accord_actif"] and f["date_fin_accord"]
                and date.fromisoformat(f["date_fin_accord"]) >= jour and f["remise_pct"])


def chiffrer(fiche: FicheChantier, produits: dict, regles: dict, fournisseurs: dict, jour: date) -> dict:
    avertissements, lignes = [], []
    maj_pct = Decimal(0)
    appliquees = []
    for cle, code in CODES_MAJORATION.items():
        if getattr(fiche, cle):
            pct = Decimal(str(regles[code]["majoration_pose_pct"]))
            maj_pct += pct
            appliquees.append({"code": code, "pct": float(pct), "mention": regles[code]["mention"]})

    totaux_tva: dict[float, dict] = {}
    for dem in fiche.lignes:
        p = produits.get(dem.produit)
        if p is None:
            raise KeyError(dem.produit)
        d = decider_tva(p, fiche.age_logement_ans, fiche.local_pro, regles)
        f = fournisseurs.get(p["fournisseur"])
        remise = Decimal(str(f["remise_pct"])) if _accord_valide(f, jour) else Decimal(0)
        if f and f["remise_pct"] and not _accord_valide(f, jour):
            avertissements.append(f"Accord {p['fournisseur']} non valable au {jour} : aucune remise appliquée "
                                  f"(ligne {p['ref']}).")
        q = dem.quantite
        fourniture = _m(Decimal(str(p["prix_vente_ht"])) * q)
        heures = (Decimal(str(p["temps_pose_h"])) * q * (1 + maj_pct / 100)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        pose = _m(heures * Decimal(str(p["taux_horaire_ht"])))
        achat_brut = Decimal(str(p["prix_achat_ht"])) * q
        achat_net = _m(achat_brut * (1 - remise / 100))
        total_ht = fourniture + pose
        tva = _m(total_ht * Decimal(str(d.taux)) / 100)
        for v in d.verifications:
            avertissements.append(f"{p['ref']} : {v}")
        lignes.append({
            "produit": p["ref"], "designation": p["designation"], "quantite": q,
            "prix_vente_unitaire_ht": float(_m(p["prix_vente_ht"])), "fourniture_ht": float(fourniture),
            "heures_pose": float(heures), "pose_ht": float(pose), "total_ht": float(total_ht),
            "taux_tva_pct": d.taux, "tva": float(tva), "regle_tva": d.regle, "explication_tva": d.explication,
            "source_tva": d.source, "tva_a_verifier": bool(d.verifications),
            "remise_fournisseur_pct": float(remise), "cout_achat_net_ht": float(achat_net),
            "marge_ht": float(fourniture - achat_net),
        })
        g = totaux_tva.setdefault(d.taux, {"base_ht": Decimal(0), "tva": Decimal(0)})
        g["base_ht"] += total_ht
        g["tva"] += tva

    total_ht = sum((Decimal(str(l["total_ht"])) for l in lignes), Decimal(0))
    total_tva = sum((v["tva"] for v in totaux_tva.values()), Decimal(0))
    if fiche.age_logement_ans is None:
        avertissements.append("Âge du logement inconnu : les taux de TVA sont provisoires.")
    return {
        "client": fiche.client, "date_calcul": jour.isoformat(),
        "statut": "brouillon_a_valider", "validation_humaine_requise": True,
        "lignes": lignes, "majorations_pose": appliquees,
        "tva_par_taux": [{"taux_pct": t, "base_ht": float(v["base_ht"]), "tva": float(v["tva"])}
                         for t, v in sorted(totaux_tva.items())],
        "total_ht": float(total_ht), "total_tva": float(total_tva), "total_ttc": float(total_ht + total_tva),
        "marge_fourniture_ht": float(sum((Decimal(str(l["marge_ht"])) for l in lignes), Decimal(0))),
        "mentions_obligatoires": sorted({regles[l["regle_tva"]]["mention"] for l in lignes
                                         if l["regle_tva"] in regles and regles[l["regle_tva"]].get("mention")}
                                        | {m["mention"] for m in appliquees}),
        "avertissements": sorted(set(avertissements)), "hypotheses": HYPOTHESES,
    }
