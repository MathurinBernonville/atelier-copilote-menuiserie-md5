"use strict";
// Même origine que l'API : aucune URL à configurer. Si le front est hébergé ailleurs,
// définir window.API_URL avant de charger ce script.
const API = window.API_URL || "";
const STATUTS = { signe: "Signé", envoye: "Envoyé", en_attente: "En attente", relance: "Relancé",
  a_refaire: "À refaire", perdu: "Perdu", a_chiffrer: "À chiffrer", inconnu: "Statut inconnu" };
const A_SUIVRE = ["envoye", "en_attente", "relance", "a_refaire"];
const VUES = { tableau: "Tableau de bord", alertes: "Alertes", predevis: "Pré-devis", tva: "Référentiel", devis: "Devis" };

const nombre = new Intl.NumberFormat("fr-FR");
const euros = n => n == null ? "n/c" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 }).format(n);
const jours = n => `${n} jour${Math.abs(n) > 1 ? "s" : ""}`;
const el = (tag, props = {}, ...enfants) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) { if (k.startsWith("data-")) e.setAttribute(k, v); else e[k] = v; }
  enfants.forEach(c => e.append(c));
  return e;
};
const $ = id => document.getElementById(id);

async function get(chemin) {
  const r = await fetch(API + chemin);
  if (!r.ok) throw new Error(`${chemin} : erreur ${r.status}`);
  return r.json();
}
async function post(chemin, corps) {
  const r = await fetch(API + chemin, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
  if (!r.ok) throw await erreurServeur(r, chemin);
  return r.json();
}
async function erreurServeur(r, chemin) {
  let detail = null;
  try { detail = (await r.json()).detail; } catch (e) { /* corps non JSON */ }
  const e = new Error(typeof detail === "string" ? detail : `${chemin} : erreur ${r.status}`);
  e.status = r.status; e.message_serveur = typeof detail === "string" ? detail : null;
  return e;
}
const virgule = n => String(n).replace(".", ",");
const eurosPrecis = n => new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(n);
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
    [nombre.format(k.a_chiffrer), "Visites à chiffrer", "Visite faite, devis à faire"],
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
  const liste = [...alertes.alertes].sort((a, b) => rang[a.gravite] - rang[b.gravite] || (b.jours ?? 0) - (a.jours ?? 0)).slice(0, 5);
  $("priorites").replaceChildren(...liste.map(a => {
    const quoi = a.type === "devis_sans_reponse" ? `Devis sans réponse depuis ${jours(a.jours)}`
      : a.type === "devis_sans_attestation" ? "5,5 % sans attestation de TVA réduite"
      : a.type === "heures_pose_depassees" ? `Pose en dépassement : +${virgule(a.ecart_pct)} % d'heures`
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
  const traitees = blocTraitees(alertes);
  if (!alertes.total) { zone.replaceChildren(el("p", { className: "vide", textContent: alertes.nb_traitees ? "Toutes les alertes sont traitées." : "Aucune alerte. Les accords et les devis sont à jour." }), traitees); return; }
  const groupe = (titre, sous, items, ligne) => items.length ? el("div", { className: "groupe" },
    el("h2", {}, titre, el("small", { textContent: sous })), el("ul", { className: "liste" }, ...items.map(x => avecAction(ligne(x), x)))) : "";
  const accords = alertes.alertes.filter(a => a.type.startsWith("accord")).sort((a, b) => a.jours - b.jours);
  const devis = alertes.alertes.filter(a => a.type === "devis_sans_reponse").sort((a, b) => b.jours - a.jours);
  const attest = alertes.alertes.filter(a => a.type === "devis_sans_attestation");
  const poses = alertes.alertes.filter(a => a.type === "heures_pose_depassees").sort((a, b) => b.ecart_pct - a.ecart_pct);
  zone.replaceChildren(
    groupe("Accords fournisseurs", `${accords.length} à surveiller`, accords, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.cible }),
        el("div", { className: "quoi", textContent: a.type === "accord_expire" ? `Expiré le ${new Date(a.date_fin).toLocaleDateString("fr-FR")} : plus de remise` : `Se termine le ${new Date(a.date_fin).toLocaleDateString("fr-FR")}` })),
      el("div", { className: "delai" }, a.type === "accord_expire" ? "Expiré" : jours(a.jours)))),
    groupe("Devis à 5,5 % sans attestation", "anciens devis PDF", attest, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.client || "Client inconnu" }), el("div", { className: "quoi", textContent: `Devis ${a.cible} : le taux n'est pas justifiable en cas de contrôle` })),
      el("div", { className: "delai", textContent: "5,5 %" }))),
    groupe("Poses plus longues que prévu", "ouvrages à plus de 10 % d'écart", poses, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.cible }), el("div", { className: "quoi", textContent: a.message.split(" : ")[1] })),
      el("div", { className: "delai" }, "+" + virgule(a.ecart_pct) + " %", el("small", { textContent: "d'heures" })))),
    groupe("Devis sans réponse", "plus de 10 jours, les plus anciens d'abord", devis, a => el("li", { className: "ligne " + a.gravite },
      el("div", {}, el("div", { className: "qui", textContent: a.client || "Client inconnu" }), el("div", { className: "quoi", textContent: `Devis ${a.cible}` })),
      el("div", { className: "delai" }, String(a.jours), el("small", { textContent: "jours" })))),
    traitees);
}

/* Traitement d'une alerte : Bruno la marque comme traitée, avec un commentaire. Elle sort de la liste et de l'accueil. */
async function rechargerAlertes() {
  const al = await get("/alertes");
  accueil(al); priorites(al); vueAlertes(al);
}

function avecAction(li, a) {
  const message = el("p", { className: "validation-message", role: "alert" });
  const commentaire = el("input", { type: "text", maxLength: 300, placeholder: "Ce qui a été fait (facultatif)", ariaLabel: "Commentaire" });
  const ok = el("button", { type: "button", textContent: "Marquer comme traitée" });
  const formulaire = el("div", { className: "traitement", hidden: true }, commentaire, ok, message);
  const ouvrir = el("button", { type: "button", className: "lien-bouton", textContent: "Traiter" });
  ouvrir.addEventListener("click", () => { formulaire.hidden = !formulaire.hidden; if (!formulaire.hidden) commentaire.focus(); });
  ok.addEventListener("click", async () => {
    ok.disabled = true; message.textContent = "";
    try { await post("/alertes/traiter", { type: a.type, cible: a.cible, commentaire: commentaire.value }); await rechargerAlertes(); }
    catch (e) { message.textContent = e.message_serveur || "Enregistrement impossible pour le moment."; ok.disabled = false; }
  });
  li.append(el("div", { className: "ligne-action" }, ouvrir), formulaire);
  return li;
}

function blocTraitees(al) {
  if (!al.nb_traitees) return "";
  return el("details", { className: "traitees" },
    el("summary", { textContent: `Alertes traitées (${al.nb_traitees})` }),
    el("ul", { className: "liste" }, ...al.traitees.map(a => {
      const rouvrir = el("button", { type: "button", className: "lien-bouton", textContent: "Rouvrir" });
      rouvrir.addEventListener("click", async () => {
        rouvrir.disabled = true;
        try { await post("/alertes/rouvrir", { type: a.type, cible: a.cible }); await rechargerAlertes(); } catch (e) { rouvrir.disabled = false; }
      });
      const t = a.traitement;
      return el("li", { className: "ligne ligne--traitee" },
        el("div", {}, el("div", { className: "qui", textContent: a.client ? `${a.cible}, ${a.client}` : a.cible }), el("div", { className: "quoi", textContent: a.message }),
          el("div", { className: "quoi", textContent: `Traitée le ${new Date(t.date_traitement).toLocaleDateString("fr-FR")} par ${t.par}${t.commentaire ? " : " + t.commentaire : ""}` })),
        el("div", { className: "delai" }, rouvrir));
    })));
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

/* ---------- Question au référentiel ---------- */
const EXAMPLE_QUESTIONS = ["Mme Chauvin, j'ai mis 20 %, c'est bon ?", "la baie des gaudain c'est à combien de tva",
  "fenêtres PVC dans une maison construite en 1975", "Quel fournisseur a un accord actif ?",
  "Qui fournit la baie alu ?", "L'accord avec Millet est-il encore valable ?"];
const VAT_CHECKS = { match: "✅ Conforme au devis", mismatch: "⚠️ Écart : le devis annonce", missing: "TVA absente du devis" };
const ITEM_STATUSES = { confirmed: ["confirme", "Confirmé"], to_check: ["a_verifier", "À vérifier"] };
const AGREEMENT_STATUSES = { active: ["confirme", "Accord actif"], expired: ["a_verifier", "Accord expiré"],
  inactive: ["a_verifier", "Accord inactif"], none: ["a_verifier", "Sans accord"] };
const UNDERSTANDING_NOTES = { llm: "Question comprise par le LLM, réponse calculée à partir du référentiel.",
  rules: "Question comprise par les règles, sans LLM." };
const formatRate = n => virgule(n) + " %";
const SPEECH_LANG = "fr-FR";
const SpeechRecognitionApi = window.SpeechRecognition || window.webkitSpeechRecognition;
const MICRO_ERRORS = { "not-allowed": "Micro refusé : autorisez-le dans le navigateur, puis réessayez.",
  "no-speech": "Je n'ai rien entendu, réessayez.", "audio-capture": "Aucun micro détecté.",
  network: "Reconnaissance vocale indisponible : pas de connexion au service du navigateur." };
const LISTENING_MESSAGE = "J'écoute… Parlez, puis attendez la fin de votre phrase.";

function renderVatCheck(item) {
  const label = item.vat_check === "mismatch" ? `${VAT_CHECKS.mismatch} ${formatRate(item.announced_vat_pct)}` : VAT_CHECKS[item.vat_check];
  return el("span", { className: "controle controle--" + item.vat_check, textContent: label });
}

function renderPath(path) {
  const nodes = path.flatMap((node, i) => [...(i ? [el("span", { className: "fleche", ariaHidden: "true", textContent: "→" })] : []),
    el("span", { className: "noeud", textContent: node })]);
  return el("p", { className: "chemin" }, el("span", { className: "sr", textContent: "Chemin suivi dans le graphe : " }), ...nodes);
}

function renderAnswerItem(item) {
  const [statusClass, statusLabel] = ITEM_STATUSES[item.status];
  return el("article", { className: "ligne-reponse" },
    item.quote_id ? el("p", { className: "source" }, `Devis ${item.quote_id} · ${item.client} · `,
      el("span", { className: "statut statut--" + item.quote_status, textContent: STATUTS[item.quote_status] })) : "",
    el("div", { className: "ligne-reponse-tete" },
      el("strong", { textContent: item.product_label }),
      el("span", {}, el("span", { className: "taux-ligne", textContent: formatRate(item.vat_rate_pct) }),
        el("span", { className: "pastille " + statusClass, textContent: statusLabel }))),
    item.vat_check ? renderVatCheck(item) : "",
    el("p", { textContent: item.explanation }),
    renderPath(item.path),
    el("p", { className: "citation", textContent: `Règle ${item.rule}. Source : ${item.rule_source}` }),
    item.to_check.length ? el("details", {}, el("summary", { textContent: `À vérifier (${item.to_check.length})` }),
      el("ul", {}, ...item.to_check.map(t => el("li", { textContent: t })))) : "");
}

function renderOutOfCatalogue(item) {
  return el("article", { className: "ligne-reponse" },
    el("div", { className: "ligne-reponse-tete" }, el("strong", { textContent: item.label }),
      el("span", { className: "niveau niveau--hors_referentiel", textContent: "Hors référentiel" })),
    el("p", { className: "source", textContent: `${item.quote_id ? `Devis ${item.quote_id}. ` : ""}${item.reason} Aucun taux proposé.` }));
}

function describeAgreementFacts(item) {
  const facts = [`Fournisseur : ${item.supplier}`];
  if (item.discount_pct != null) facts.push(`remise ${formatRate(item.discount_pct)}`);
  if (item.end_date) facts.push(`fin le ${new Date(item.end_date).toLocaleDateString("fr-FR")}`);
  if (item.days_left != null && item.days_left >= 0) facts.push(`${item.days_left} j restants`);
  return facts.join(" · ");
}

function renderSupplier(item) {
  const [statusClass, statusLabel] = AGREEMENT_STATUSES[item.agreement_status];
  return el("article", { className: "ligne-reponse" },
    el("div", { className: "ligne-reponse-tete" },
      el("strong", { textContent: item.product_label ?? item.supplier }),
      el("span", { className: "pastille " + statusClass, textContent: statusLabel })),
    el("p", { className: "source", textContent: describeAgreementFacts(item) }),
    renderPath(item.path),
    el("p", { className: "citation", textContent: `Source : ${item.source}` }));
}

function renderSkippedQuotes(quotes) {
  const list = quotes.map(q => `${q.quote_id} (${STATUTS[q.status]}, ${q.announced_vat_pct == null ? "TVA non renseignée" : formatRate(q.announced_vat_pct)})`);
  return el("p", { className: "note", textContent: `Devis non retenus, la TVA annoncée est différente : ${list.join(", ")}.` });
}

function renderAnswerDetails(answer) {
  return el("details", { className: "detail-reponse" }, el("summary", { textContent: "Pourquoi ? Voir le détail" }),
    ...answer.items.map(renderAnswerItem), ...answer.out_of_catalogue.map(renderOutOfCatalogue),
    ...answer.suppliers.map(renderSupplier),
    ...(answer.skipped_quotes.length ? [renderSkippedQuotes(answer.skipped_quotes)] : []));
}

function renderAnswer(answer) {
  const hasLines = answer.items.length || answer.out_of_catalogue.length || answer.suppliers.length;
  const conclusion = answer.understood ? answer.short_answer : answer.answer;
  return el("div", {},
    el("p", { className: "texte-reponse conclusion", textContent: conclusion }),
    hasLines ? renderAnswerDetails(answer) : "",
    ...(answer.understood ? answer.notes.map(n => el("p", { className: "note", textContent: n })) : []),
    el("p", { className: "note", textContent: UNDERSTANDING_NOTES[answer.understanding] }));
}

function setupVoiceInput(form, input) {
  const micro = $("question-micro"), info = $("question-voix-info");
  if (!SpeechRecognitionApi) return;
  const recognition = new SpeechRecognitionApi();
  recognition.lang = SPEECH_LANG;
  recognition.interimResults = false;
  const setListening = listening => {
    micro.setAttribute("aria-pressed", String(listening));
    micro.title = listening ? "Arrêter l'écoute" : "Parler";
  };
  micro.hidden = false;
  micro.addEventListener("click", () => micro.getAttribute("aria-pressed") === "true" ? recognition.stop() : recognition.start());
  recognition.addEventListener("start", () => { info.textContent = LISTENING_MESSAGE; setListening(true); });
  recognition.addEventListener("end", () => {
    if (info.textContent === LISTENING_MESSAGE) info.textContent = "";
    setListening(false);
  });
  recognition.addEventListener("result", ev => { input.value = ev.results[0][0].transcript; form.requestSubmit(); });
  recognition.addEventListener("error", ev => { info.textContent = MICRO_ERRORS[ev.error] ?? `Micro indisponible (${ev.error}).`; });
}

function setupReferentialTabs() {
  const tabs = [...document.querySelectorAll('[data-vue="tva"] [role="tab"]')];
  const select = tab => tabs.forEach(t => {
    const selected = t === tab;
    t.setAttribute("aria-selected", String(selected));
    t.tabIndex = selected ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = !selected;
  });
  const KEY_STEPS = { ArrowRight: 1, ArrowLeft: -1 };
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => select(tab));
    tab.addEventListener("keydown", ev => {
      if (!(ev.key in KEY_STEPS)) return;
      const next = tabs[(i + KEY_STEPS[ev.key] + tabs.length) % tabs.length];
      select(next);
      next.focus();
    });
  });
}

function setupQuestionThread() {
  const thread = $("fil-question"), form = $("form-question"), input = $("question-texte"), button = form.querySelector("button[type=submit]");
  const ask = async question => {
    const asked = el("li", { className: "bulle bulle--moi", textContent: question });
    thread.append(asked);
    const reply = el("li", { className: "bulle bulle--copilote", textContent: "Je cherche dans le référentiel…" });
    reply.setAttribute("aria-busy", "true");
    thread.append(reply);
    thread.scrollTop = asked.offsetTop;
    button.disabled = true;
    try {
      reply.replaceChildren(renderAnswer(await post("/knowledge/question", { question })));
    } catch (e) {
      reply.replaceChildren(el("p", { className: "note", textContent: `Pas de réponse (${e.message}). Vérifiez que le serveur tourne, puis reposez la question.` }));
    } finally {
      reply.removeAttribute("aria-busy");
      thread.scrollTop = asked.offsetTop;
      button.disabled = false;
      input.focus();
    }
  };
  form.addEventListener("submit", ev => {
    ev.preventDefault();
    const question = input.value.trim();
    if (question.length < 3) return;
    input.value = "";
    ask(question);
  });
  setupVoiceInput(form, input);
  $("exemples-question").replaceChildren(...EXAMPLE_QUESTIONS.map(q => {
    const b = el("button", { type: "button", textContent: q });
    b.addEventListener("click", () => ask(q));
    return b;
  }));
}

/* ---------- Devis ---------- */
const FILTRES = [["tous", "Tous", () => true], ["suivre", "À suivre", d => A_SUIVRE.includes(d.statut)],
  ["signe", "Signés", d => d.statut === "signe"], ["perdu", "Perdus", d => d.statut === "perdu"],
  ["chiffrer", "À chiffrer", d => d.statut === "a_chiffrer"]];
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

/* ---------- Heures de pose ---------- */
function vuePoses(e) {
  $("panneau-poses").hidden = false;
  $("poses-resume").textContent = `${e.poses_terminees} poses terminées : ${nombre.format(e.h_reelles)} h réelles pour ${nombre.format(e.h_prevues)} h prévues, soit ${e.ecart_pct > 0 ? "+" : ""}${virgule(e.ecart_pct)} %. ${e.poses_en_depassement} poses ont dépassé leur temps.`;
  const max = Math.max(...e.par_cause.map(c => Math.abs(c.ecart_pct)), 1);
  $("poses-causes").replaceChildren(...e.par_cause.map(c => el("li", {},
    el("span", { className: "barres-nom", textContent: c.cause }),
    el("span", { className: "barres-piste", ariaHidden: "true" }, el("span", { className: "barres-valeur", style: `width:${Math.max(2, 100 * Math.abs(c.ecart_pct) / max)}%` })),
    el("span", { className: "barres-chiffre", textContent: `${c.ecart_pct > 0 ? "+" : ""}${virgule(c.ecart_pct)} %` }),
    el("span", { className: "barres-aide", textContent: `${c.poses} poses` }))));
}

/* ---------- Anciens devis ---------- */
function vueAnciens(liste) {
  $("nb-anciens").textContent = `${liste.length} devis PDF lus et recalculés. Les contrôles sont arithmétiques ou documentaires.`;
  $("corps-anciens").replaceChildren(...liste.map(d => el("tr", {},
    el("td", { textContent: d.numero }), el("td", { textContent: d.client }),
    el("td", { className: "num", textContent: eurosPrecis(d.total_ht) }),
    el("td", { className: "num", textContent: d.taux_tva == null ? "n/c" : virgule(d.taux_tva) + " %" }),
    d.anomalies.length ? el("td", {}, el("details", {}, el("summary", { textContent: `${d.anomalies.length} à vérifier` }),
      el("ul", {}, ...d.anomalies.map(t => el("li", { textContent: t }))))) : el("td", { className: "ok-cell", textContent: "Aucun" }))));
}

/* ---------- Pré-devis ---------- */
const NIVEAUX = { exact: "Correspondance exacte", approchante: "À confirmer", hors_referentiel: "Hors référentiel" };
const GRAVITES = { bloquant: "À traiter avant envoi", a_confirmer: "À confirmer", info: "Pour information" };
function vuePredevis(notes) {
  const choix = $("note-choix"), texte = $("note-texte"), zoneFiche = $("zone-fiche"), brouillon = $("zone-brouillon");
  choix.replaceChildren(...notes.map(n => el("option", { value: n.id, textContent: `${n.id.replace("note_", "Note ")} : ${n.apercu}` })));
  const charger = async () => {
    try { texte.value = (await get("/notes/" + choix.value)).texte; } catch (e) { texte.value = ""; }
    zoneFiche.replaceChildren(el("p", { className: "vide", textContent: "Lancez l'analyse pour voir la fiche proposée." }));
    brouillon.hidden = true;
  };
  choix.addEventListener("change", charger);
  charger();

  $("form-note").addEventListener("submit", async ev => {
    ev.preventDefault();
    brouillon.hidden = true;
    try { afficherFiche(await post("/pre-devis/extraire", { texte: texte.value })); }
    catch (e) { echec(zoneFiche, e); }
  });

  function afficherFiche(x) {
    const f = x.fiche;
    const points = ["bloquant", "a_confirmer", "info"].map(g => {
      const l = x.points_a_verifier.filter(p => p.gravite === g);
      return l.length ? el("div", { className: "points points--" + g }, el("h3", { textContent: GRAVITES[g] }),
        el("ul", {}, ...l.map(p => el("li", { textContent: p.message })))) : "";
    });
    const infos = x.informations.length ? el("div", { className: "points points--info" }, el("h3", { textContent: "Ce que dit la note" }),
      el("ul", {}, ...x.informations.map(t => el("li", { textContent: t })))) : "";
    if (!f) {
      zoneFiche.replaceChildren(el("h2", { textContent: "Aucun ouvrage à chiffrer" }), ...points, infos); return;
    }
    const age = el("input", { id: "f-age", type: "number", min: 0, step: 1, value: f.age_logement_ans ?? "", placeholder: "Inconnu" });
    const coche = (id, nom, v) => el("label", { className: "coche" }, el("input", { id, type: "checkbox", checked: v }), nom);
    const lignes = x.lignes_extraites.map((l, i) => el("tr", { className: l.produit ? "" : "ligne-exclue" },
      el("td", {}, l.produit ? el("input", { type: "number", min: 0, max: 500, value: l.quantite, className: "qte", "data-produit": l.produit, ariaLabel: `Quantité : ${l.designation}` })
        : el("span", { textContent: l.quantite })),
      el("td", {}, el("strong", { textContent: l.designation }), el("div", { className: "source", textContent: `Note : « ${l.texte} »` })),
      el("td", {}, el("span", { className: "niveau niveau--" + (l.niveau === "exact" && l.alertes.length ? "approchante" : l.niveau), textContent: l.niveau === "exact" && l.alertes.length ? "Exacte, à confirmer" : NIVEAUX[l.niveau] }))));
    const aller = el("button", { type: "button", textContent: "Chiffrer le brouillon" });
    aller.addEventListener("click", async () => {
      const produits = {};
      zoneFiche.querySelectorAll(".qte").forEach(i => { const q = parseInt(i.value, 10) || 0; if (q > 0) produits[i.dataset.produit] = q; });
      if (!Object.keys(produits).length) { brouillon.hidden = false; brouillon.replaceChildren(el("p", { className: "vide", textContent: "Aucune quantité à chiffrer. Saisissez au moins une quantité." })); return; }
      const body = { client: f.client, age_logement_ans: age.value === "" ? null : Number(age.value), local_pro: false,
        depose_totale: $("f-depose").checked, etage_sans_ascenseur: $("f-etage").checked, hyper_centre: $("f-centre").checked,
        lignes: Object.entries(produits).map(([produit, quantite]) => ({ produit, quantite })) };
      try { afficherBrouillon(await post("/pre-devis/chiffrer", body), x, body); } catch (e) { echec(brouillon, e); brouillon.hidden = false; }
    });
    zoneFiche.replaceChildren(
      el("h2", { textContent: `Fiche proposée pour ${f.client || "client à préciser"}` }),
      el("div", { className: "table-zone table-zone--court" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", { className: "num", textContent: "Qté" }), el("th", { textContent: "Ouvrage" }), el("th", { textContent: "Correspondance" }))),
        el("tbody", {}, ...lignes))),
      el("div", { className: "reglages" },
        el("div", {}, el("label", { htmlFor: "f-age", textContent: "Âge du logement, en années" }), age),
        el("div", { className: "cases" }, coche("f-depose", "Dépose totale (+25 % de temps de pose)", f.depose_totale),
          coche("f-etage", "Étage sans ascenseur (+15 %)", f.etage_sans_ascenseur), coche("f-centre", "Hyper-centre (+10 %)", f.hyper_centre))),
      ...points, infos, aller);
    zoneFiche.dataset.budget = x.budget_max ?? "";
  }

  function afficherBrouillon(r, x, corps) {
    brouillon.hidden = false;
    const budget = x.budget_max;
    const reste = x.ouvrages_non_chiffres ? " Des ouvrages non chiffrés s'y ajouteront." : "";
    const lignes = r.lignes.map(l => el("tr", {},
      el("td", { className: "num", textContent: l.quantite }), el("td", { textContent: l.designation }),
      el("td", { className: "num", textContent: eurosPrecis(l.fourniture_ht) }),
      el("td", { className: "num", textContent: `${virgule(l.heures_pose)} h, ${eurosPrecis(l.pose_ht)}` }),
      el("td", { className: "num" }, `${virgule(l.taux_tva_pct)} %`, l.tva_a_verifier ? el("span", { className: "niveau niveau--approchante", textContent: "À vérifier" }) : "")));
    brouillon.replaceChildren(
      el("div", { className: "bandeau" }, el("strong", { textContent: "Brouillon à valider par Bruno." }), " Rien n'est envoyé au client."),
      el("h2", { textContent: "Chiffrage du brouillon" }),
      el("div", { className: "table-zone table-zone--court" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", { className: "num", textContent: "Qté" }), el("th", { textContent: "Ouvrage" }), el("th", { className: "num", textContent: "Fourniture HT" }), el("th", { className: "num", textContent: "Pose HT" }), el("th", { className: "num", textContent: "TVA" }))),
        el("tbody", {}, ...lignes))),
      el("dl", { className: "totaux" },
        el("div", {}, el("dt", { textContent: "Total HT" }), el("dd", { textContent: eurosPrecis(r.total_ht) })),
        el("div", {}, el("dt", { textContent: "TVA" }), el("dd", { textContent: eurosPrecis(r.total_tva) })),
        el("div", { className: "ttc" }, el("dt", { textContent: "Total TTC" }), el("dd", { textContent: eurosPrecis(r.total_ttc) }))),
      ...(budget ? [el("p", { className: "budget " + (r.total_ttc > budget ? "depasse" : x.ouvrages_non_chiffres ? "reserve" : "respecte"), textContent:
        (r.total_ttc > budget ? `Le total TTC dépasse de ${eurosPrecis(r.total_ttc - budget)} le budget annoncé de ${eurosPrecis(budget)}.`
          : `Le total TTC reste sous le budget annoncé de ${eurosPrecis(budget)}.`) + reste })] : []),
      ...(r.avertissements.length ? [el("h3", { textContent: "À vérifier avant d'annoncer ce prix" }), el("ul", {}, ...r.avertissements.map(t => el("li", { textContent: t })))] : []),
      ...(r.mentions_obligatoires.length ? [el("h3", { textContent: "Mentions à faire figurer sur le devis" }), el("ul", {}, ...r.mentions_obligatoires.map(t => el("li", { textContent: t })))] : []),
      el("h3", { textContent: "Hypothèses du calcul, à valider" }), el("ul", {}, ...r.hypotheses.map(t => el("li", { textContent: t }))),
      blocValidation(r, x, corps));
    brouillon.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function blocValidation(r, x, corps) {
    const nonChiffres = x.lignes_extraites.filter(l => !l.produit).map(l => `${l.quantite} × ${l.designation}`);
    const zone = el("div", { className: "validation" }, el("h2", { textContent: "Validation par Bruno" }));
    const message = el("p", { className: "validation-message", role: "alert" });
    const accuse = el("input", { type: "checkbox", id: "v-accuse" });
    const code = el("input", { type: "password", id: "v-code", autocomplete: "off", ariaLabel: "Code de validation" });
    const champCode = el("div", { hidden: true }, el("label", { htmlFor: "v-code", textContent: "Code de validation" }), code);
    const bouton = el("button", { type: "button", textContent: "Valider ce devis" });
    zone.append(
      el("p", { className: "note", textContent: "Le PDF du devis n'est téléchargeable qu'après cette validation. Le serveur recalcule les montants au moment de valider." }),
      ...(r.avertissements.length ? [el("label", { className: "coche" }, accuse, "J'ai pris connaissance des points à vérifier ci-dessus.")] : []),
      ...(nonChiffres.length ? [el("p", { className: "budget reserve", textContent: `Non inclus dans ce devis : ${nonChiffres.join(" ; ")}. Ils seront mentionnés sur le PDF.` })] : []),
      champCode, bouton, message);
    get("/devis-valides/config").then(c => { champCode.hidden = !c.code_requis; }).catch(() => {});
    bouton.addEventListener("click", async () => {
      message.textContent = "";
      if (r.avertissements.length && !accuse.checked) { message.textContent = "Cochez la case pour confirmer que vous avez lu les points à vérifier."; return; }
      bouton.disabled = true;
      try {
        const dv = await post("/devis-valides", { fiche: corps, avertissements_pris_en_compte: accuse.checked, ouvrages_non_chiffres: nonChiffres, code: code.value || null });
        zone.replaceChildren(el("div", { className: "bandeau bandeau--ok" }, el("strong", { textContent: `Devis ${dv.numero} validé.` }),
          ` ${eurosPrecis(dv.total_ttc)} TTC.`),
          el("a", { className: "lien-action", href: `${API}/devis-valides/${encodeURIComponent(dv.numero)}/pdf`, download: "", textContent: "Télécharger le devis (PDF)" }));
        chargerValides();
      } catch (e) { message.textContent = e.message_serveur || "Validation impossible pour le moment."; bouton.disabled = false; }
    });
    return zone;
  }

  /* Dictée : le navigateur transcrit, le texte s'ajoute à la note et reste modifiable avant l'analyse. */
  (function dictee() {
    const micro = $("note-micro"), info = $("note-voix-info");
    if (!SpeechRecognitionApi) { info.textContent = "Dictée indisponible dans ce navigateur : utilisez Chrome ou Edge."; return; }
    const rec = new SpeechRecognitionApi();
    rec.lang = SPEECH_LANG; rec.continuous = true; rec.interimResults = false;
    const etat = on => { micro.setAttribute("aria-pressed", String(on)); micro.title = on ? "Arrêter la dictée" : "Dicter la note"; };
    micro.hidden = false;
    micro.addEventListener("click", () => micro.getAttribute("aria-pressed") === "true" ? rec.stop() : rec.start());
    rec.addEventListener("start", () => { info.textContent = "Dictée en cours… Parlez, puis cliquez de nouveau sur le micro pour arrêter."; etat(true); });
    rec.addEventListener("end", () => { if (info.textContent.startsWith("Dictée en cours")) info.textContent = "Dictée terminée : relisez le texte avant d'analyser."; etat(false); });
    rec.addEventListener("result", ev => {
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        if (ev.results[i].isFinal) texte.value = (texte.value.trimEnd() + " " + ev.results[i][0].transcript.trim()).trim();
      }
    });
    rec.addEventListener("error", ev => { info.textContent = MICRO_ERRORS[ev.error] ?? `Micro indisponible (${ev.error}).`; etat(false); });
  })();

  /* Import d'un PDF de notes : le serveur en extrait le texte, qui arrive dans la zone de note à relire. */
  $("note-pdf").addEventListener("change", async ev => {
    const fichier = ev.target.files[0], info = $("note-pdf-info");
    if (!fichier) return;
    if (fichier.size > 5 * 1024 * 1024) { info.textContent = "PDF trop volumineux (5 Mo maximum)."; ev.target.value = ""; return; }
    info.textContent = "Lecture du PDF…";
    try {
      const r = await fetch(API + "/notes/importer-pdf", { method: "POST", headers: { "Content-Type": "application/pdf" }, body: fichier });
      if (!r.ok) throw await erreurServeur(r, "/notes/importer-pdf");
      const d = await r.json();
      texte.value = d.texte;
      zoneFiche.replaceChildren(el("p", { className: "vide", textContent: "Lancez l'analyse pour voir la fiche proposée." }));
      brouillon.hidden = true;
      info.textContent = `Texte de « ${fichier.name} » chargé (${d.pages} page${d.pages > 1 ? "s" : ""}${d.tronque ? ", tronqué" : ""}). Relisez-le avant d'analyser.`;
    } catch (e) { info.textContent = e.message_serveur || "Lecture du PDF impossible."; }
    ev.target.value = "";
  });
}

/* ---------- Devis validés ---------- */
async function chargerValides() {
  const zone = $("liste-valides");
  try {
    const liste = await get("/devis-valides");
    $("panneau-valides").hidden = false;
    zone.replaceChildren(...(liste.length ? liste.map(d => el("li", { className: "valide" },
      el("div", {}, el("strong", { textContent: d.numero }), el("div", { className: "source", textContent: `${d.client || "Client à préciser"} · validé le ${new Date(d.date_validation).toLocaleDateString("fr-FR")} par ${d.valide_par}` })),
      el("span", { className: "num", textContent: eurosPrecis(d.total_ttc) + " TTC" }),
      el("a", { href: `${API}/devis-valides/${encodeURIComponent(d.numero)}/pdf`, download: "", textContent: "Télécharger le PDF" })))
      : [el("li", { className: "vide", textContent: "Aucun devis validé pour le moment." })]));
  } catch (e) { $("panneau-valides").hidden = true; }
}

/* ---------- Démarrage ---------- */
route();
setupQuestionThread();
setupReferentialTabs();
Promise.allSettled([get("/dashboard"), get("/alertes"), get("/produits"), get("/devis?limit=500"), get("/planning/ecarts"), get("/devis-anciens"), get("/notes")]).then(([d, a, p, dv, pl, an, nt]) => {
  if (d.status === "fulfilled") { indicateurs(d.value); graphique(d.value.ca_previsionnel_par_mois); $("avertissement").textContent = d.value.avertissement; }
  else { echec($("indicateurs"), d.reason); $("titre-tableau").textContent = "Tableau de bord indisponible"; }
  if (a.status === "fulfilled") { accueil(a.value); priorites(a.value); vueAlertes(a.value); }
  else { echec($("zone-alertes"), a.reason); echec($("priorites"), a.reason); }
  if (p.status === "fulfilled") vueTva(p.value); else echec($("reponse-tva"), p.reason);
  if (dv.status === "fulfilled") vueDevis(dv.value); else echec($("corps-devis"), dv.reason);
  if (pl.status === "fulfilled") vuePoses(pl.value);
  if (an.status === "fulfilled") vueAnciens(an.value); else echec($("corps-anciens"), an.reason);
  if (nt.status === "fulfilled") vuePredevis(nt.value); else echec($("zone-fiche"), nt.reason);
  chargerValides();
});
