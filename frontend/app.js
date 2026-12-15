"use strict";
// Même origine que l'API : aucune URL à configurer. Si le front est hébergé ailleurs,
// définir window.API_URL avant de charger ce script.
const API = window.API_URL || "";
const STATUTS = { signe: "Signé", envoye: "Envoyé", en_attente: "En attente", relance: "Relancé",
  a_refaire: "À refaire", perdu: "Perdu", inconnu: "Sans statut" };
const A_SUIVRE = ["envoye", "en_attente", "relance", "a_refaire"];
const VUES = { tableau: "Tableau de bord", alertes: "Alertes", tva: "Question TVA", devis: "Devis" };

const nombre = new Intl.NumberFormat("fr-FR");
const euros = n => n == null ? "n/c" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);
const jours = n => `${n} jour${Math.abs(n) > 1 ? "s" : ""}`;
const el = (tag, props = {}, ...enfants) => {
  const e = Object.assign(document.createElement(tag), props);
  enfants.forEach(c => e.append(c));
  return e;
};
const $ = id => document.getElementById(id);

async function get(chemin) {
  const r = await fetch(API + chemin);
  if (!r.ok) throw new Error(`${chemin} : erreur ${r.status}`);
  return r.json();
}
const echec = (zone, e) => zone.replaceChildren(el("p", { className: "note",
  textContent: `Impossible de charger ces données (${e.message}). Vérifiez que le serveur tourne, puis rechargez la page.` }));

/* ---------- Navigation ---------- */
function route() {
  const vue = (location.hash.replace("#/", "") || "tableau");
  const actif = VUES[vue] ? vue : "tableau";
  document.querySelectorAll(".vue").forEach(s => { s.hidden = s.dataset.vue !== actif; });
  document.querySelectorAll("[data-lien]").forEach(a => {
    if (a.dataset.lien === actif) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.title = `${VUES[actif]} · Copilote d'atelier`;
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);

/* ---------- Tableau de bord ---------- */
function accueil(alertes) {
  const ref = new Date(alertes.date_reference + "T12:00:00");
  $("accueil-date").textContent = ref.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const h = new Date().getHours();
  const salut = h < 12 ? "Bonjour" : h < 18 ? "Bon après-midi" : "Bonsoir";
  const proches = alertes.alertes.filter(a => a.type === "accord_bientot_expire");
  const expires = alertes.alertes.filter(a => a.type === "accord_expire");
  const sans = alertes.alertes.filter(a => a.type === "devis_sans_reponse");
  let titre;
  if (proches.length) {
    const j = Math.min(...proches.map(a => a.jours));
    titre = `${proches.length} accord${proches.length > 1 ? "s" : ""} fournisseur${proches.length > 1 ? "s" : ""} arrive${proches.length > 1 ? "nt" : ""} à échéance dans ${jours(j)}`;
  } else if (sans.length) titre = `${sans.length} devis attendent une réponse`;
  else titre = "Rien d'urgent pour le moment";
  $("titre-tableau").textContent = titre;
  const details = [];
  if (expires.length) details.push(`L'accord ${expires.map(a => a.cible).join(", ")} est déjà expiré.`);
  if (sans.length) details.push(`${sans.length} devis sont sans réponse depuis plus de 10 jours.`);
  $("accueil-detail").textContent = `${salut} Bruno. ` + details.join(" ");
  $("accueil-lien").hidden = alertes.total === 0;
}

function indicateurs(d) {
  const k = d.kpi, ca = d.ca_previsionnel_par_mois.reduce((s, m) => s + m.montant, 0);
  const items = [
    [nombre.format(k.en_cours), "Devis en cours", `${k.total} devis suivis`],
    [k.taux_signature_pct == null ? "n/c" : String(k.taux_signature_pct).replace(".", ",") + " %", "Taux de signature", `${k.signes} signés, ${k.perdus} perdus`],
    [nombre.format(k.statut_inconnu), "Devis sans statut", "À compléter, exclus du taux"],
    [euros(ca), "Chiffre d'affaires prévisionnel", "HT ou TTC non précisé"],
  ];
  $("indicateurs").replaceChildren(...items.map(([v, n, a]) => el("div", { className: "indic" },
    el("div", { className: "indic-valeur", textContent: v }), el("div", { className: "indic-nom", textContent: n }),
    el("div", { className: "indic-aide", textContent: a }))));
}

const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
function graphique(mois) {
  const NS = "http://www.w3.org/2000/svg", L = 560, H = 272, g = 40, droite = 6, haut = 18, base = 220, regle = 14;
  const zone = L - g - droite, larg = zone / mois.length;
  const max = Math.max(...mois.map(m => m.montant), 1), plafond = Math.ceil(max / 20000) * 20000;
  const y = v => base - (v / plafond) * (base - haut);
  const nom = m => +m.mois.slice(5) - 1;
  const top = mois.reduce((a, m) => m.montant > a.montant ? m : a, mois[0]);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${L} ${H}`); svg.setAttribute("width", "100%");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Chiffre d'affaires prévisionnel par mois. Maximum en ${MOIS[nom(top)]} : ${euros(top.montant)}.`);
  const ajout = (tag, attrs, texte) => {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([a, v]) => n.setAttribute(a, v));
    if (texte != null) n.textContent = texte;
    svg.append(n); return n;
  };
  for (let i = 0; i <= 4; i++) {
    const v = (plafond / 4) * i;
    ajout("line", { x1: g, x2: L - droite, y1: y(v), y2: y(v), class: "grille" });
    ajout("text", { x: g - 8, y: y(v) + 4, "text-anchor": "end", class: "axe" }, v === 0 ? "0" : Math.round(v / 1000) + " k");
  }
  mois.forEach((m, i) => {
    const x = g + i * larg, w = larg * 0.6, bx = x + (larg - w) / 2;
    const r = ajout("rect", { class: "barre" + (m === top ? " barre--pic" : ""), x: bx, y: y(m.montant), width: w, height: base - y(m.montant), rx: 2 });
    r.append(Object.assign(document.createElementNS(NS, "title"), { textContent: `${MOIS[nom(m)]} : ${euros(m.montant)}` }));
    ajout("text", { x: bx + w / 2, y: y(m.montant) - 6, "text-anchor": "middle", class: "valeur" }, Math.round(m.montant / 1000));
  });
  // Mètre ruban : l'axe des mois, avec ses graduations. Les noms des mois sont sous le ruban, bien lisibles.
  ajout("rect", { x: g, y: base + 6, width: zone, height: regle, class: "ruban", rx: 2 });
  mois.forEach((m, i) => {
    const x = g + i * larg;
    for (let t = 0; t < 4; t++) ajout("line", { x1: x + (larg * t) / 4, x2: x + (larg * t) / 4, y1: base + 6, y2: base + 6 + (t === 0 ? 9 : 5), class: "graduation" });
    ajout("text", { x: x + larg / 2, y: base + 6 + regle + 17, "text-anchor": "middle", class: "mois" }, MOIS_COURT[nom(m)]);
  });
  ajout("line", { x1: g + zone, x2: g + zone, y1: base + 6, y2: base + 15, class: "graduation" });
  $("graphique").replaceChildren(svg);
}

function priorites(alertes) {
  const rang = { haute: 0, moyenne: 1 };
  const liste = [...alertes.alertes].sort((a, b) => rang[a.gravite] - rang[b.gravite] || b.jours - a.jours).slice(0, 5);
  $("priorites").replaceChildren(...liste.map(a => {
    const quoi = a.type === "devis_sans_reponse" ? `Devis sans réponse depuis ${jours(a.jours)}`
      : a.type === "accord_expire" ? `Accord expiré depuis le ${new Date(a.date_fin).toLocaleDateString("fr-FR")}`
      : `Accord à échéance dans ${jours(a.jours)}`;
    return el("li", { className: a.gravite }, el("span", { className: "qui", textContent: a.client ? `${a.cible}, ${a.client}` : a.cible }),
      el("span", { className: "quoi", textContent: quoi }));
  }));
}

/* ---------- Alertes ---------- */
function vueAlertes(alertes) {
  const nb = $("nb-alertes"); nb.textContent = alertes.total; nb.hidden = alertes.total === 0;
  const zone = $("zone-alertes");
  if (!alertes.total) { zone.replaceChildren(el("p", { className: "vide", textContent: "Aucune alerte. Les accords et les devis sont à jour." })); return; }
  const groupe = (titre, sous, items, ligne) => items.length ? el("div", { className: "groupe" },
    el("h2", {}, titre, el("small", { textContent: sous })), el("ul", { className: "liste" }, ...items.map(ligne))) : "";
  const accords = alertes.alertes.filter(a => a.type !== "devis_sans_reponse").sort((a, b) => a.jours - b.jours);
  const devis = alertes.alertes.filter(a => a.type === "devis_sans_reponse").sort((a, b) => b.jours - a.jours);
  zone.replaceChildren(
    groupe("Accords fournisseurs", `${accords.length} à surveiller`, accords, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.cible }),
        el("div", { className: "quoi", textContent: a.type === "accord_expire" ? `Expiré le ${new Date(a.date_fin).toLocaleDateString("fr-FR")} : plus de remise` : `Se termine le ${new Date(a.date_fin).toLocaleDateString("fr-FR")}` })),
      el("div", { className: "delai" }, a.type === "accord_expire" ? "Expiré" : jours(a.jours)))),
    groupe("Devis sans réponse", "plus de 10 jours, les plus anciens d'abord", devis, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.client || "Client inconnu" }), el("div", { className: "quoi", textContent: `Devis ${a.cible}` })),
      el("div", { className: "delai" }, String(a.jours), el("small", { textContent: "jours" })))));
}

/* ---------- TVA ---------- */
function vueTva(produits) {
  const sel = $("tva-produit"), rep = $("reponse-tva");
  const parCategorie = {};
  produits.forEach(p => (parCategorie[p.categorie] ||= []).push(p));
  sel.replaceChildren(...Object.entries(parCategorie).map(([cat, ps]) => el("optgroup", { label: cat },
    ...ps.map(p => el("option", { value: p.ref, textContent: p.designation })))));
  $("form-tva").addEventListener("submit", async ev => {
    ev.preventDefault();
    const age = $("tva-age").value;
    const params = new URLSearchParams({ produit: sel.value, local_pro: $("tva-pro").checked });
    if (age !== "") params.set("age_logement_ans", age);
    try {
      const r = await get("/referentiel/tva?" + params);
      rep.replaceChildren(
        el("div", {}, el("span", { className: "taux", textContent: String(r.taux_tva_pct).replace(".", ",") + " %" }),
          el("span", { className: "pastille " + r.statut, textContent: r.statut === "confirme" ? "Confirmé" : "À vérifier" })),
        el("p", { textContent: r.explication }),
        el("p", { className: "citation", textContent: `Règle ${r.regle}. Source : ${r.source}` }),
        ...(r.a_verifier.length ? [el("strong", { textContent: "Avant d'annoncer ce taux, vérifiez :" }),
          el("ul", {}, ...r.a_verifier.map(t => el("li", { textContent: t })))] : []));
    } catch (e) { echec(rep, e); }
  });
}

/* ---------- Devis ---------- */
const FILTRES = [["tous", "Tous", () => true], ["suivre", "À suivre", d => A_SUIVRE.includes(d.statut)],
  ["signe", "Signés", d => d.statut === "signe"], ["perdu", "Perdus", d => d.statut === "perdu"],
  ["inconnu", "Sans statut", d => d.statut === "inconnu"]];
function vueDevis(tous) {
  let filtre = "tous";
  const corps = $("corps-devis"), zoneFiltres = $("filtres"), champ = $("recherche");
  const afficher = () => {
    const f = FILTRES.find(x => x[0] === filtre)[2], t = champ.value.trim().toLowerCase();
    const lignes = tous.filter(d => f(d) && (!t || `${d.client} ${d.id}`.toLowerCase().includes(t)));
    $("nb-devis").textContent = `${lignes.length} devis affichés sur ${tous.length}`;
    if (!lignes.length) { corps.replaceChildren(el("tr", {}, el("td", { colSpan: 7, className: "ok-cell", textContent: "Aucun devis ne correspond. Changez de filtre ou effacez la recherche." }))); return; }
    corps.replaceChildren(...lignes.map(d => el("tr", {},
      el("td", { textContent: d.id }), el("td", { textContent: d.date ? new Date(d.date).toLocaleDateString("fr-FR") : "n/c" }),
      el("td", { textContent: d.client || "n/c" }), el("td", { textContent: d.ville || "n/c" }),
      el("td", { className: "num", textContent: euros(d.montant) }),
      el("td", {}, el("span", { className: "statut statut--" + d.statut, textContent: STATUTS[d.statut] || d.statut })),
      d.anomalies ? el("td", {}, el("details", {}, el("summary", { textContent: "À vérifier" }),
        el("ul", {}, ...d.anomalies.split("; ").map(t => el("li", { textContent: t }))))) : el("td", { className: "ok-cell", textContent: "Aucun" }))));
  };
  zoneFiltres.replaceChildren(...FILTRES.map(([cle, nom, fn]) => {
    const b = el("button", { type: "button", textContent: `${nom} (${tous.filter(fn).length})` });
    b.setAttribute("aria-pressed", cle === filtre);
    b.addEventListener("click", () => { filtre = cle; zoneFiltres.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", x === b)); afficher(); });
    return b;
  }));
  champ.addEventListener("input", afficher);
  afficher();
}

/* ---------- Démarrage ---------- */
route();
Promise.allSettled([get("/dashboard"), get("/alertes"), get("/produits"), get("/devis?limit=500")]).then(([d, a, p, dv]) => {
  if (d.status === "fulfilled") { indicateurs(d.value); graphique(d.value.ca_previsionnel_par_mois); $("avertissement").textContent = d.value.avertissement; }
  else { echec($("indicateurs"), d.reason); $("titre-tableau").textContent = "Tableau de bord indisponible"; }
  if (a.status === "fulfilled") { accueil(a.value); priorites(a.value); vueAlertes(a.value); }
  else { echec($("zone-alertes"), a.reason); echec($("priorites"), a.reason); }
  if (p.status === "fulfilled") vueTva(p.value); else echec($("reponse-tva"), p.reason);
  if (dv.status === "fulfilled") vueDevis(dv.value); else echec($("corps-devis"), dv.reason);
});
