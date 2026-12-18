from typing import Literal
from pydantic import BaseModel, Field


class LigneExtraite(BaseModel):
    reference_suggeree: str | None = None
    designation: str
    quantite: int = Field(default=1, ge=1, le=200)
    dimensions_cm: str | None = Field(default=None, description="Format 'L x H cm', ex. '120 x 140 cm'")
    materiau_ou_fournisseur: str | None = None
    extrait_source: str | None = None


class ExtractionPreDevis(BaseModel):
    lignes: list[LigneExtraite] = Field(default_factory=list)
    depose_totale: bool | None = None
    logement_plus_2_ans: bool | None = None
    etage: int | None = None
    sans_ascenseur: bool | None = None
    hyper_centre: bool | None = None
    equipement: Literal["aucun", "nacelle", "echafaudage"] | None = None
    nb_poseurs: int | None = Field(default=None, ge=1, le=10)
    incertitudes: list[str] = Field(default_factory=list)