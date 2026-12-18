"""Chargement du planning des poses de Bruno (heures prévues et réelles)."""
import openpyxl


def charger(chemin):
    """Retourne une ligne par pose. Les heures réelles sont absentes tant que la pose n'est pas faite."""
    ws = openpyxl.load_workbook(chemin, data_only=True).worksheets[0]
    lignes = []
    for i, r in enumerate(ws.iter_rows(min_row=3, values_only=True), start=3):
        if not any(v is not None for v in r):
            continue
        semaine, jour, equipe, client, adresse, ouvrage, prevues, reelles, note = r[:9]
        lignes.append({"semaine": semaine, "jour": jour, "equipe": equipe, "client": client, "adresse": adresse,
                       "ouvrage": ouvrage, "h_prevues": prevues, "h_reelles": reelles, "note": note,
                       "ligne_source": i})
    return lignes
