"use strict";
// Même origine que l'API : pas de configuration d'URL. Si le front est hébergé ailleurs,
// définir window.API_URL avant de charger ce script.
const API = window.API_URL || "";
const STATUTS = { signe: "Signé", envoye: "Envoyé", en_attente: "En attente", relance: "Relancé",
  a_refaire: "À refaire", perdu: "Perdu", inconnu: "Inconnu" };
const euros = n => n == null ? "n/c" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);
const el = (tag, props = {}, ...enfants) => {
  const e = Object.assign(document.createElement(tag), props);
  enfants.forEach(c => e.append(c));
  return e;
};
async function get(chemin) {
  const r = await fetch(API + chemin);
  if (!r.ok) throw new Error(`${chemin} : ${r.status}`);
  return r.json();
}
function erreur(zone, e) {
  zone.replaceChildren(el("p", { className: "note", textContent: "Chargement impossible : " + e.message }));
}

async function tableau() {
  const zone = document.getElementById("cartes");
  try {
    const d = await get("/dashboard"), k = d.kpi;
    const cartes = [
      [k.en_cours, "Devis en cours", ""],
      [k.taux_signature_pct == null ? "n/c" : k.taux_signature_pct + " %", "Taux de signature", `${k.signes} signés, ${k.perdus} perdus`],
      [k.statut_inconnu, "Devis sans statut", "exclus du taux de signature"],
      [k.total, "Devis suivis", "après nettoyage"],
    ];
    zone.replaceChildren(...cartes.map(([v, l, det]) =>
      el("div", { className: "carte" }, el("div", { className: "valeur", textContent: v }),
        el("div", { className: "libelle", textContent: l }), el("div", { className: "detail", textContent: det }))));
    graphique(d.ca_previsionnel_par_mois);
    document.getElementById("avertissement").textContent = d.avertissement;
  } catch (e) { erreur(zone, e); }
}

function graphique(mois) {
  const NS = "http://www.w3.org/2000/svg", L = 640, H = 220, bas = 30, haut = 14;
  const max = Math.max(...mois.map(m => m.montant), 1), larg = L / mois.length;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${L} ${H}`); svg.setAttribute("width", "100%");
  const ajout = (nom, attrs, texte) => {
    const n = document.createElementNS(NS, nom);
    Object.entries(attrs).forEach(([a, v]) => n.setAttribute(a, v));
    if (texte != null) n.textContent = texte;
    svg.append(n); return n;
  };
  mois.forEach((m, i) => {
    const h = (m.montant / max) * (H - bas - haut), x = i * larg + larg * 0.15, w = larg * 0.7;
    const r = ajout("rect", { x, y: H - bas - h, width: w, height: h, fill: "#7a4e2d", rx: 3 });
    r.append(Object.assign(document.createElementNS(NS, "title"), { textContent: `${m.mois} : ${euros(m.montant)}` }));
    ajout("text", { x: x + w / 2, y: H - 12, "text-anchor": "middle" }, m.mois.slice(5));
    ajout("text", { x: x + w / 2, y: H - bas - h - 4, "text-anchor": "middle" }, Math.round(m.montant / 1000) + " k");
  });
  document.getElementById("graphique").replaceChildren(svg);
}

async function alertes() {
  const ul = document.getElementById("liste-alertes");
  try {
    const d = await get("/alertes");
    document.getElementById("nb-alertes").textContent = d.total;
    const ordre = { haute: 0, moyenne: 1 };
    d.alertes.sort((a, b) => ordre[a.gravite] - ordre[b.gravite]);
    ul.replaceChildren(...d.alertes.map(a => el("li", { className: a.gravite, textContent: a.message })));
  } catch (e) { erreur(ul, e); }
}

async function tva() {
  const sel = document.getElementById("tva-produit"), rep = document.getElementById("reponse-tva");
  try {
    (await get("/produits")).forEach(p => sel.append(el("option", { value: p.ref, textContent: `${p.designation} (${p.ref})` })));
  } catch (e) { erreur(rep, e); rep.hidden = false; return; }
  document.getElementById("form-tva").addEventListener("submit", async ev => {
    ev.preventDefault();
    const age = document.getElementById("tva-age").value;
    const params = new URLSearchParams({ produit: sel.value, local_pro: document.getElementById("tva-pro").checked });
    if (age !== "") params.set("age_logement_ans", age);
    try {
      const r = await get("/referentiel/tva?" + params);
      rep.replaceChildren(
        el("div", { className: "taux", textContent: r.taux_tva_pct + " %" }),
        el("span", { className: "pastille " + r.statut, textContent: r.statut === "confirme" ? "Confirmé" : "À vérifier" }),
        el("p", { textContent: r.explication }),
        el("p", { className: "note", textContent: `Règle ${r.regle} · ${r.source}` }),
        ...(r.a_verifier.length ? [el("ul", {}, ...r.a_verifier.map(t => el("li", { textContent: t })))] : []));
      rep.hidden = false;
    } catch (e) { erreur(rep, e); rep.hidden = false; }
  });
}

async function devis() {
  const corps = document.getElementById("corps-devis"), filtre = document.getElementById("filtre-statut");
  const charger = async () => {
    try {
      const lignes = await get("/devis?limit=500" + (filtre.value ? "&statut=" + filtre.value : ""));
      corps.replaceChildren(...lignes.map(d => el("tr", {},
        el("td", { textContent: d.id }), el("td", { textContent: d.date || "n/c" }),
        el("td", { textContent: d.client || "n/c" }), el("td", { textContent: d.ville || "n/c" }),
        el("td", { textContent: euros(d.montant) }), el("td", { textContent: STATUTS[d.statut] || d.statut }),
        el("td", { className: "anom", textContent: d.anomalies }))));
    } catch (e) { erreur(corps, e); }
  };
  filtre.addEventListener("change", charger);
  charger();
}

tableau(); alertes(); tva(); devis();
