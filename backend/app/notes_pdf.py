"""Texte d'un PDF de notes de chantier. Le PDF est une donnée non fiable : taille, pages et contenu bornés."""
import re
from io import BytesIO

from pypdf import PdfReader

TAILLE_MAX = 5 * 1024 * 1024
PAGES_MAX = 20
TEXTE_MAX = 5000  # même borne que la zone de note


class PdfIllisible(ValueError):
    pass


def extraire_texte(data: bytes) -> dict:
    try:
        lecteur = PdfReader(BytesIO(data))
        if lecteur.is_encrypted:
            raise PdfIllisible("PDF protégé par un mot de passe : impossible de le lire.")
        pages = lecteur.pages[:PAGES_MAX]
        texte = "\n".join((p.extract_text() or "") for p in pages)
    except PdfIllisible:
        raise
    except Exception as e:  # pypdf lève des erreurs variées sur les fichiers abîmés
        raise PdfIllisible("PDF illisible ou abîmé.") from e
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    if len(texte) < 10:
        raise PdfIllisible("Ce PDF ne contient pas de texte (scan ou photo). La lecture d'image n'est pas disponible : "
                           "collez le texte ou dictez la note.")
    return {"texte": texte[:TEXTE_MAX], "pages": len(pages), "tronque": len(texte) > TEXTE_MAX or len(lecteur.pages) > PAGES_MAX}
