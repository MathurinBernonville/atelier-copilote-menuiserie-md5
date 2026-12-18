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
5. Anciens devis : facturés aux tarifs perso de Bruno (onglet « tarifs perso »), écart de -30 % à +62 % avec le référentiel. Qui fait foi pour le prix de vente ?
6. Poses : 42 des 92 poses terminées dépassent leur temps, +10,7 % d'heures au total, +20,8 % quand le client est absent. Faut-il intégrer cette cause aux temps de pose du chiffrage ?
7. Local commercial dans un immeuble (SCI Tilleuls) : une fiche par régime de TVA, ou plusieurs régimes dans une même fiche ?

## Décidé lors de l'intégration des nouvelles données
- Notes de chantier -> fiche par règles, sans LLM pour l'instant. `extraire()` renvoie une structure fixe : un extracteur LLM pourra la produire à son tour sans toucher au chiffrage.
- Un ouvrage absent du référentiel (fenêtre cintrée, volet battant bois) n'est jamais chiffré à un prix approchant : il est listé « à traiter avant envoi ».
- Substitutions signalées « à confirmer » : fenêtre alu 1 vantail chiffrée comme 2 vantaux, essence de bois (chêne retenu), « PE » lu comme porte d'entrée.
- La dépose totale (+25 % de temps de pose) est retenue quand la note le dit, avec case décochable dans l'écran Pré-devis. L'accès étroit n'entraîne pas la majoration d'accès : décision de Bruno.
- Sw relevé sur le devis exemple pour deux produits (0,45 et 0,40), dans un fichier séparé et avec sa source.
- Hors périmètre pour l'instant : les 6 factures scannées (OCR), le rapprochement compta / devis signés.

## Précisé par le groupe
- Statut vide dans le suivi de Bruno : visite faite, devis pas encore fait. Affiché comme « À chiffrer ».

## Validation par Bruno et devis PDF
- Le PDF n'existe que pour un devis validé. À la validation, le serveur recalcule le chiffrage depuis la fiche (les montants du navigateur ne sont jamais repris), puis fige fiche et chiffrage : le PDF reprend exactement ce qui a été validé.
- Les données internes (marge, remise fournisseur, prix d'achat, hypothèses) restent à l'écran de Bruno et n'apparaissent pas sur le PDF ; un test le vérifie.
- Un devis dont l'âge du logement est inconnu ne peut pas être validé. Les points à vérifier doivent être cochés comme lus. Les ouvrages non chiffrés sont listés sur le PDF.
- Limite assumée : pas de compte utilisateur. Code partagé optionnel, à remplacer par une vraie authentification avant tout usage réel.

## Traitement des alertes
- Bruno marque une alerte comme traitée avec un commentaire (ce qui a été fait). Elle quitte la liste, le compteur et l'accueil, et reste consultable et réouvrable dans « Alertes traitées ».
- Choix assumé : on ne corrige pas les données sources depuis l'écran (suivi Excel, planning). La source de vérité reste les fichiers de Bruno ; modifier ses données depuis l'application demanderait une vraie base d'écriture et une gestion des droits, hors périmètre.

## Dictée et import de notes
- Dictée par la reconnaissance vocale du navigateur, import limité aux PDF contenant du texte. Dans les deux cas le texte arrive dans la zone de note : Bruno le relit avant de lancer l'analyse, rien n'est analysé automatiquement.

## Charte graphique
- Couleurs et polices relevées sur le site public de l'entreprise (orange #F26100, anthracite #222221, gris #F0F0F0, texte #414B5A ; Raleway et Open Sans). Le groupe indique avoir l'accord officiel de l'entreprise.
- Le logo officiel n'est pas repris : monogramme neutre « AM » en attendant le fichier fourni par l'entreprise.
- L'application reste présentée comme une démo avec des données fictives.
