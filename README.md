# Atelier copilote Menuiserie MD5

Copilote d'atelier pour Bruno (Ateliers Michel, cas et données fictifs) : tableau de bord des devis,
alertes, et réponses TVA / RGE qui citent leur règle. Projet MD5 Data & IA x Mandelbrot, décembre 2026.

## Architecture (état actuel)

```
data/raw/            fichiers sources de Bruno, fictifs : suivi des devis, compta, référentiel, planning des poses,
                     notes de chantier (notes/), anciens devis PDF (anciens_devis/), compléments Sw
backend/etl/         nettoyage du suivi, planning, lecture et contrôle des PDF, référentiel -> SQLite + graphe
backend/app/rules.py règles TVA / RGE explicites (le LLM n'a jamais la main sur un taux)
backend/app/extraction.py note de chantier -> brouillon de fiche (règles, sans LLM, point d'entrée remplaçable)
backend/app/chiffrage.py  moteur de chiffrage déterministe
backend/app/main.py  API FastAPI (OpenAPI sur /docs)
backend/tests/       tests pytest
frontend/            interface (HTML / CSS / JS natif), servie par l'API sur `/`
```

Base : SQLite (reconstruite à chaque démarrage depuis `data/raw`). Graphe : tables `graph_nodes` /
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

## Routes

| Route | Rôle |
|---|---|
| `GET /dashboard` | devis en cours, taux de signature, CA prévisionnel par mois |
| `GET /produits` | liste des produits du référentiel |
| `GET /alertes` | accords fournisseurs, devis sans réponse, devis à 5,5 % sans attestation, ouvrages dont les poses dépassent le prévu |
| `GET /devis` | devis nettoyés (filtre `statut`) |
| `GET /notes`, `GET /notes/{id}` | notes de chantier disponibles |
| `POST /pre-devis/extraire` | note de chantier -> fiche proposée, correspondances produit, points à vérifier (brouillon) |
| `GET /planning/ecarts` | heures prévues et réelles des poses, par ouvrage et par cause |
| `GET /devis-anciens` | anciens devis PDF relus et contrôlés (arithmétique, attestation, prix du référentiel) |
| `POST /pre-devis/chiffrer` | chiffre une fiche de chantier (brouillon à valider, jamais envoyé seul) |
| `GET /referentiel/tva` | taux de TVA d'un produit, règle appliquée, source, points à vérifier |
| `GET /referentiel/graphe/{noeud}` | voisins d'un noeud du graphe |

## Limites connues

- Sw (facteur solaire) absent du référentiel : connu seulement pour PVC-FEN-CONF-04 (0,45) et PVC-PORTE-FEN-05 porte-fenêtre (0,40), relevé sur le devis exemple (`data/raw/complements_produits.csv`). Pour les autres fenêtres, la réponse reste `a_verifier`.
- Volet solaire Bubendorff : Delta R = 0,22 alors que la règle exige strictement plus de 0,22 : TVA 10 %.
- Suivi des devis : dates sans année supposées en 2026, statut « ok » lu comme signé, 22 visites à chiffrer (statut vide = devis pas encore fait),
  montants HT/TTC non précisés. Chaque ligne garde ses anomalies dans la colonne `anomalies`.
- Chiffrage : trois hypothèses à faire valider (remise fournisseur sur le prix d'achat, majorations de pose additionnées, pose à la TVA de la ligne), renvoyées dans chaque réponse.
- Extraction des notes : par règles, testée sur 4 notes. Les correspondances « approchantes » (fenêtre alu 1 vantail lue comme 2 vantaux, essence de bois, dimensions hors standard) et les ouvrages hors référentiel (fenêtre cintrée, volets battants bois) sont signalés, jamais chiffrés en silence.
- Les anciens devis PDF sont facturés aux tarifs perso de Bruno, pas à ceux du référentiel (par exemple +41 % sur la fenêtre PVC) : question ouverte sur la source de vérité.
- Pas encore : extracteur LLM, OCR des factures scannées, rapprochement comptable, déploiement.
