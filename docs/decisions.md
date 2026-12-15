# Décisions et questions ouvertes

## Décidé
- FastAPI + SQLite pour aller vite ; Postgres (Supabase) possible si le déploiement l'exige.
- Graphe en tables SQL pour l'instant ; migration Neo4j / RDF à discuter avec Michel.
- Les taux de TVA sont calculés par `rules.py`, jamais par le LLM.

## À trancher avec Marine / Michel / Hakim
1. Sw absent : considérer la règle comme satisfaite ou rendre « à vérifier » ?
2. Le référentiel Excel fait-il foi face aux tableurs de Bruno (fournisseurs et prix différents) ?
3. Les montants du suivi sont-ils HT ou TTC ?
4. Statut « ok » : signé ?
