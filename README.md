# Atelier copilote Menuiserie MD5

Copilote d'atelier pour Bruno (Ateliers Michel, cas et données fictifs) : tableau de bord des devis,
alertes, et réponses TVA / RGE, fournisseurs et accords qui citent leur règle. Projet MD5 Data & IA x Mandelbrot, décembre 2026.

**Application en ligne : https://atelier-copilote-menuiserie-md5-production.up.railway.app/**

**Vidéo de démo : https://drive.google.com/file/d/1IH3orCMWjiXEjRP-5QVtKNvBG5P6AW_l/view?usp=sharing**

## Ce que Bruno peut faire

| Écran | Ce qu'il fait |
|---|---|
| **Tableau de bord** | devis en cours, taux de signature, chiffre d'affaires prévisionnel par mois, ce qu'il faut traiter en premier, écarts d'heures de pose entre le prévu et le réel |
| **Alertes** | accords fournisseurs qui expirent, devis sans réponse, devis à 5,5 % sans attestation, poses qui dépassent le prévu ; Bruno marque une alerte comme traitée avec un commentaire, ou la rouvre |
| **Pré-devis** | Bruno choisit, dicte au micro ou importe en PDF une note de chantier ; il reçoit une fiche avec les points à vérifier, puis un chiffrage en brouillon. Rien ne part sans lui : il valide le devis, qui est numéroté et figé, puis télécharge le PDF client |
| **Référentiel** | Bruno pose sa question au clavier ou **au micro** (« Quelle TVA pour le devis de Gaudin ? », « Quel fournisseur a un accord actif ? ») ; la réponse commence par une phrase simple, puis « Pourquoi ? » montre la règle, la source et le chemin dans le graphe. Un second onglet calcule la TVA d'un produit selon l'âge du logement |
| **Devis** | suivi des devis nettoyé, avec filtre par statut, recherche et anomalies détectées ; anciens devis PDF relus et contrôlés (calculs, attestation, prix du référentiel) |

**À la voix** : un petit micro dans le champ de question du Référentiel et dans la note du Pré-devis permet de parler
au lieu de taper, pratique sur un chantier les mains prises. Le texte reconnu s'affiche et reste modifiable ; dans le
Référentiel, la question part toute seule. Reconnaissance vocale du navigateur (Chrome ou Edge).

## Architecture (état actuel)

![Architecture du copilote d'atelier](docs/architecture.svg)

Version image pour une présentation : `docs/architecture.png`.

```
data/raw/            fichiers sources de Bruno, fictifs : suivi des devis, compta, référentiel, planning des poses,
                     notes de chantier (notes/), anciens devis PDF (anciens_devis/), compléments Sw
backend/etl/         nettoyage du suivi, planning, lecture et contrôle des PDF, référentiel -> SQLite + graphe
backend/app/rules.py règles TVA / RGE explicites (le LLM n'a jamais la main sur un taux)
backend/app/extraction.py note de chantier -> brouillon de fiche (règles, sans LLM, point d'entrée remplaçable)
backend/app/chiffrage.py  moteur de chiffrage déterministe
backend/app/devis_valides.py, devis_pdf.py  devis validés par Bruno (base SQLite séparée) et PDF client
backend/app/alertes_traitees.py  alertes marquées comme traitées par Bruno (même base séparée que les devis validés)
backend/app/notes_pdf.py  texte d'un PDF de notes importé (bornes de taille, de pages, de contenu)
backend/app/main.py  API FastAPI (OpenAPI sur /docs)
backend/app/question_entities.py, llm_understanding.py  question en langage naturel -> entités du référentiel
backend/app/graph_answer.py, supplier_answer.py, graph_paths.py  réponses du référentiel en parcourant le graphe
backend/evals/       17 questions de test relues à la main (`make eval`)
backend/tests/       tests pytest
frontend/            interface (HTML / CSS / JS natif), servie par l'API sur `/`
```

Base : SQLite (reconstruite par `make db` ou `python -m etl.build_db` depuis `data/raw`). Graphe : tables `graph_nodes` /
`graph_edges` (produit -> fournisseur -> accord ; produit -> règle -> taux de TVA).

## Lancer en local (PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m etl.build_db
uvicorn app.main:app --reload
```

Puis ouvrir http://127.0.0.1:8000/ (interface) ou http://127.0.0.1:8000/docs (API). Tests : `python -m pytest -q tests`.

## Lancer en local (macOS / Linux, depuis la racine du dépôt)

```bash
make install   # crée backend/.venv et installe les dépendances
make db        # reconstruit backend/copilote.db depuis data/raw
make run       # lance le serveur avec backend/.env (PORT=8000 par défaut)
make test      # tests du backend, sans LLM
make eval      # pose les 17 questions de test
```

LLM optionnel, dans `backend/.env` (jamais commité) : `LLM_API_KEY`, `LLM_BASE_URL` et `LLM_MODEL`
(API compatible OpenAI, par exemple Groq). Sans clé, les questions sont comprises par les règles seules.

## Déploiement (Render)
`render.yaml` décrit le service : Render installe les dépendances, reconstruit la base depuis `data/raw` et lance l'API, qui sert aussi le front. Variables d'environnement à régler dans le tableau de bord Render : `GROQ_API_KEY` (extraction LLM, facultative) et `VALIDATION_CODE` (généré automatiquement). Aucun secret n'est dans le dépôt. L'offre gratuite met le service en veille après inactivité (premier chargement lent) et son disque est éphémère : les devis validés sont perdus à chaque redéploiement.

## Routes

| Route | Rôle |
|---|---|
| `GET /dashboard` | devis en cours, taux de signature, CA prévisionnel par mois |
| `GET /produits` | liste des produits du référentiel |
| `GET /alertes` | alertes à traiter (accords fournisseurs, devis sans réponse, devis à 5,5 % sans attestation, ouvrages dont les poses dépassent le prévu) et alertes déjà traitées |
| `POST /alertes/traiter`, `POST /alertes/rouvrir` | Bruno marque une alerte comme traitée avec un commentaire, ou la rouvre |
| `GET /devis` | devis nettoyés (filtre `statut`) |
| `GET /notes`, `GET /notes/{id}` | notes de chantier disponibles |
| `POST /pre-devis/extraire` | note de chantier -> fiche proposée, correspondances produit, points à vérifier (brouillon) |
| `GET /planning/ecarts` | heures prévues et réelles des poses, par ouvrage et par cause |
| `GET /devis-anciens` | anciens devis PDF relus et contrôlés (arithmétique, attestation, prix du référentiel) |
| `POST /pre-devis/chiffrer` | chiffre une fiche de chantier (brouillon à valider, jamais envoyé seul) |
| `POST /notes/importer-pdf` | texte d'un PDF de notes (corps = le PDF, 5 Mo max, texte seulement) à relire puis analyser |
| `POST /devis-valides` | Bruno valide : le serveur recalcule le chiffrage, numérote (DEV-AAAA-MMJJ-NNN) et fige le devis |
| `GET /devis-valides`, `GET /devis-valides/{numero}` | devis validés |
| `GET /devis-valides/{numero}/pdf` | PDF du devis, uniquement pour un devis validé |
| `GET /devis-valides/config` | indique si un code de validation est exigé |
| `GET /referentiel/tva` | taux de TVA d'un produit, règle appliquée, source, points à vérifier |
| `GET /referentiel/graphe/{noeud}` | voisins d'un noeud du graphe |
| `POST /knowledge/question` | question en langage naturel (TVA d'un produit, d'un client ou d'un devis ; fournisseurs et accords), réponse qui cite sa règle, sa source et son chemin dans le graphe |

## Question au référentiel (GraphRAG)

Bruno pose une question (« Quelle TVA pour le devis de Gaudin ? », « Quel fournisseur a un accord actif ? »).
La réponse se fait en trois temps :

1. **Comprendre** : on repère dans la question des types métier fixés à l'avance (client, produit, fournisseur,
   âge du logement, TVA annoncée, local professionnel), puis on relie chaque mention à un identifiant du
   référentiel (« baie alu » -> `KL-BAIE-ALU-02`). Un identifiant absent du graphe est refusé.
2. **Parcourir le graphe** : produit -> règle -> taux de TVA, produit -> fournisseur -> accord, client -> devis -> produits.
3. **Répondre** : le taux vient des règles de `rules.py`, la validité d'un accord de `chiffrage.py`. Le texte est
   écrit par le code, jamais par le LLM. Chaque ligne cite sa règle, sa source et son chemin dans le graphe.

**Pourquoi des tables SQL et pas Neo4j** : le graphe a 144 noeuds et 289 liens, et les autres modules (tableau de bord,
alertes, chiffrage) lisent déjà la même base SQLite. Deux tables `graph_nodes` / `graph_edges` suffisent à ce volume,
sans second serveur à déployer. SQL et graphe sont complémentaires : les tables portent les données, le graphe porte les liens.

**Ordre de compréhension : LLM d'abord, règles en secours.** Chaque question part d'abord au LLM, qui ne renvoie
que des mots (noms de clients, de produits, année du logement) ; les règles prennent le relais s'il ne répond pas.
L'inverse (règles d'abord, LLM seulement quand elles échouent) serait plus rapide et consommerait moins d'appels,
mais il faut alors décider quand les règles « ont échoué ». Exemple : dans « TVA de la baie alu chez Gaudain », les règles
trouvent la baie mais ratent le client mal orthographié ; elles ont trouvé quelque chose, le LLM ne serait pas appelé,
et la réponse serait incomplète. Sur les 17 questions de test : 16/17 justes avec le LLM, 13/17 avec les règles seules.
Nous avons choisi la précision ; l'ordre inverse est dans la feuille de route.

## Limites connues

- Sw (facteur solaire) absent du référentiel : connu seulement pour PVC-FEN-CONF-04 (0,45) et PVC-PORTE-FEN-05 porte-fenêtre (0,40), relevé sur le devis exemple (`data/raw/complements_produits.csv`). Pour les autres fenêtres, la réponse reste `a_verifier`.
- Volet solaire Bubendorff : Delta R = 0,22 alors que la règle exige strictement plus de 0,22 : TVA 10 %.
- Suivi des devis : dates sans année supposées en 2026, statut « ok » lu comme signé, 22 visites à chiffrer (statut vide = devis pas encore fait),
  montants HT/TTC non précisés. Chaque ligne garde ses anomalies dans la colonne `anomalies`.
- Chiffrage : trois hypothèses à faire valider (remise fournisseur sur le prix d'achat, majorations de pose additionnées, pose à la TVA de la ligne), renvoyées dans chaque réponse.
- Extraction des notes : par règles, testée sur 4 notes. Les correspondances « approchantes » (fenêtre alu 1 vantail lue comme 2 vantaux, essence de bois, dimensions hors standard) et les ouvrages hors référentiel (fenêtre cintrée, volets battants bois) sont signalés, jamais chiffrés en silence.
- Les anciens devis PDF sont facturés aux tarifs perso de Bruno, pas à ceux du référentiel (par exemple +41 % sur la fenêtre PVC) : question ouverte sur la source de vérité.
- Validation : aucune authentification réelle. Un code partagé optionnel (`VALIDATION_CODE`, variable d'environnement) protège le bouton ; sans lui, toute personne ayant l'URL peut valider. Le devis validé est enregistré dans un fichier SQLite séparé (`VALIDES_PATH`, par défaut à côté de la base) que `make db` n'efface pas, mais qui disparaît sur un hébergement à disque éphémère.
- Alertes traitées : on enregistre seulement la décision de masquer l'alerte (et un commentaire), la donnée source n'est pas modifiée. Une alerte traitée le reste même si sa valeur évolue (par exemple plus de jours sans réponse) : elle se rouvre à la main. Cette action n'est pas protégée par le code de validation.
- Le PDF client ne contient ni marge, ni remise fournisseur, ni prix d'achat. SIRET et assurance décennale sont à compléter. Il est marqué « devis de démonstration, données fictives ».
- Validation refusée si l'âge du logement est inconnu (TVA provisoire) ; les points à vérifier doivent être pris en compte par une case à cocher.
- Dictée : reconnaissance vocale du navigateur (Chrome ou Edge), le texte dicté s'ajoute à la note et reste modifiable. Elle envoie l'audio au service du navigateur : à n'utiliser qu'avec des notes fictives.
- Import de notes : PDF avec texte uniquement. Un scan ou une photo est refusé avec un message (pas d'OCR). Import de photo non fait.
- Pas encore : extracteur LLM branché sur l'écran Pré-devis, OCR des factures scannées, rapprochement comptable.
- Question au référentiel : ne couvre pas encore les chantiers, les commerciaux ni les catégories de produits de l'ontologie du kit ;
  une faute de frappe sur un client n'est comprise que par le LLM ; la saisie vocale utilise la reconnaissance de Chrome.
