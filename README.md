# Atelier copilote Menuiserie MD5

Copilote d'atelier pour Bruno (Ateliers Michel, cas et données fictifs) : tableau de bord des devis,
alertes, et réponses TVA / RGE qui citent leur règle. Projet MD5 Data & IA x Mandelbrot, décembre 2026.

## Architecture (état actuel)

```
data/raw/            fichiers sources de Bruno (xlsx, csv), fictifs
backend/etl/         nettoyage du suivi des devis + chargement du référentiel -> SQLite + graphe
backend/app/rules.py règles TVA / RGE explicites (le LLM n'a jamais la main sur un taux)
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
| `GET /alertes` | accords fournisseurs, devis sans réponse depuis plus de 10 jours |
| `GET /devis` | devis nettoyés (filtre `statut`) |
| `POST /pre-devis/chiffrer` | chiffre une fiche de chantier (brouillon à valider, jamais envoyé seul) |
| `GET /referentiel/tva` | taux de TVA d'un produit, règle appliquée, source, points à vérifier |
| `GET /referentiel/graphe/{noeud}` | voisins d'un noeud du graphe |

## Limites connues

- Sw (facteur solaire) absent du référentiel : la règle RGE-FEN-01 ne peut pas être confirmée, la réponse est `a_verifier`.
- Volet solaire Bubendorff : Delta R = 0,22 alors que la règle exige strictement plus de 0,22 : TVA 10 %.
- Suivi des devis : dates sans année supposées en 2026, statut « ok » lu comme signé, 22 devis sans statut,
  montants HT/TTC non précisés. Chaque ligne garde ses anomalies dans la colonne `anomalies`.
- Chiffrage : trois hypothèses à faire valider (remise fournisseur sur le prix d'achat, majorations de pose additionnées, pose à la TVA de la ligne), renvoyées dans chaque réponse.
- Pas encore : pré-devis par LLM, OCR des factures, rapprochement comptable, déploiement.
