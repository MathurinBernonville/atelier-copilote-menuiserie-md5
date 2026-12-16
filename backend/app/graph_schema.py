from enum import StrEnum


class NodeType(StrEnum):
    PRODUCT = "Produit"
    SUPPLIER = "Fournisseur"
    AGREEMENT = "Accord"
    RULE = "Regle"
    VAT_RATE = "TauxTVA"
    CLIENT = "Client"
    QUOTE = "Devis"


class Relation(StrEnum):
    SUPPLIED_BY = "FOURNI_PAR"
    HAS_AGREEMENT = "A_ACCORD"
    FALLS_UNDER = "RELEVE_DE"
    APPLIES_RATE = "APPLIQUE_TAUX"
    REQUESTED = "A_DEMANDE"
    CONCERNS = "CONCERNE"
