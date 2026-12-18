"""Génère le PDF client d'un devis VALIDÉ. N'imprime jamais les données internes de Bruno
(prix d'achat, remise fournisseur, marge, hypothèses de calcul)."""
from datetime import date
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ENCRE, ORANGE, GRIS = colors.HexColor("#222221"), colors.HexColor("#F26100"), colors.HexColor("#6a6a66")


def _cp(s) -> str:
    """Texte compatible avec les polices PDF standard (Latin-1 + euro)."""
    s = str(s).replace("\u202f", " ").replace("\u00a0", " ")
    return s.encode("cp1252", "replace").decode("cp1252")


def _t(s) -> str:
    """Valeur venant des données : échappée pour ne jamais être lue comme du balisage."""
    return _cp(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def eur(x) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " €"


def pct(x) -> str:
    return f"{x:g}".replace(".", ",") + " %"


def generer(dv: dict) -> bytes:
    c = dv["chiffrage"]
    st = getSampleStyleSheet()
    normal = ParagraphStyle("n", parent=st["Normal"], fontName="Helvetica", fontSize=9, leading=12, textColor=ENCRE)
    petit = ParagraphStyle("p", parent=normal, fontSize=8, leading=10.5, textColor=GRIS)
    titre = ParagraphStyle("t", parent=normal, fontName="Helvetica-Bold", fontSize=20, leading=24)
    h = ParagraphStyle("h", parent=normal, fontName="Helvetica-Bold", fontSize=10.5, spaceBefore=10, spaceAfter=4)
    droite = ParagraphStyle("d", parent=normal, alignment=2)
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=f"Devis {dv['numero']}", author="Ateliers Michel")
    jour = date.fromisoformat(dv["date_validation"])
    age = dv["fiche"].get("age_logement_ans")
    P = lambda s, stl=normal: Paragraph(_cp(s), stl)

    el = [P(f"DEVIS n° {dv['numero']}", titre),
          P(f"Émis le {jour:%d/%m/%Y} · valable un mois", petit), Spacer(1, 4 * mm)]
    ident = Table([[
        [P("<b>Ateliers Michel</b>"), P("Menuiserie RGE, Maine-et-Loire", petit),
         P("SIRET : à compléter · Assurance décennale : à compléter", petit)],
        [P("<b>Client</b>"), P(_t(dv["client"] or "Client à préciser")),
         P(f"Logement de {age:g} ans" if age is not None else "", petit)]]], colWidths=[85 * mm, 85 * mm])
    ident.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 1, ORANGE),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    el += [ident, Spacer(1, 5 * mm)]

    rows = [[P("Qté", petit), P("Désignation", petit), P("Fourniture HT", droite), P("Pose HT", droite),
             P("Total HT", droite), P("TVA", droite)]]
    for l in c["lignes"]:
        rows.append([P(str(l["quantite"])), P(_t(l["designation"])), P(eur(l["fourniture_ht"]), droite),
                     P(f"{l['heures_pose']:g} h · {eur(l['pose_ht'])}".replace(".", ","), droite),
                     P(eur(l["total_ht"]), droite), P(pct(l["taux_tva_pct"]), droite)])
    tab = Table(rows, colWidths=[10 * mm, 66 * mm, 25 * mm, 32 * mm, 24 * mm, 13 * mm], repeatRows=1)
    tab.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6e6e6")),
                             ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#d6d6d6")),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    el += [tab, Spacer(1, 4 * mm)]

    tot = [[P("Total HT"), P(eur(c["total_ht"]), droite)]]
    for t in c["tva_par_taux"]:
        tot.append([P(f"TVA {pct(t['taux_pct'])} sur {eur(t['base_ht'])}"), P(eur(t["tva"]), droite)])
    tot.append([P("<b>Total TTC</b>"), P(f"<b>{eur(c['total_ttc'])}</b>", droite)])
    tt = Table(tot, colWidths=[110 * mm, 40 * mm], hAlign="RIGHT")
    tt.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 1, ENCRE), ("TOPPADDING", (0, 0), (-1, -1), 2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    el.append(tt)

    if dv["ouvrages_non_chiffres"]:
        el += [P("Ouvrages non inclus dans ce devis", h),
               P("Ils seront chiffrés séparément : " + " ; ".join(_t(o) for o in dv["ouvrages_non_chiffres"]) + ".")]
    mentions = list(c.get("mentions_obligatoires", []))
    if any(t["taux_pct"] < 20 for t in c["tva_par_taux"]):
        mentions.append("TVA à taux réduit : une attestation, signée par le client, est à joindre au devis.")
    if mentions:
        el.append(P("Mentions", h))
        el += [P("• " + _t(m), petit) for m in mentions]
    el += [Spacer(1, 6 * mm),
           P(f"Devis validé par {_t(dv['valide_par'])} le {jour:%d/%m/%Y}. Bon pour accord du client : date, signature.", normal),
           Spacer(1, 10 * mm),
           P("Devis de démonstration : données fictives, exercice pédagogique MD5. Aucune valeur contractuelle.", petit)]

    def pied(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(18 * mm, 10 * mm, _t(f"Devis {dv['numero']} · Ateliers Michel (fictif)"))
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(el, onFirstPage=pied, onLaterPages=pied)
    return buf.getvalue()
