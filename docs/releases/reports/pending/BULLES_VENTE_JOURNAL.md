# Bulles de la page de vente (28/12)

Demande d'Alex, qui remplace la pile animée du fil de vente (chantier B de SPEC_06) :
temps restant et stock en badges fixes ; bulles réservées aux événements, une seule à la
fois, 3 à 4 s, au moins 10 s d'écart ; rien sur le nom, le prix ni le bouton de commande ;
aucune donnée inventée.

- Haut de page collé (`.hf-top`) : en-tête, « Ferme dans », place réservée de 40 px.
  Les badges de stock restent sur chaque carte (mis à jour par `hf-live-pulse.js`).
- Événement = message du flux absent du relevé précédent (stock bas, commandes, prix promo,
  nouvel article). Aucun changement serveur ; le temps restant n'est plus une bulle.
- Bienvenue conservée : une fois par session et par boutique, mêmes règles de durée.
- Pas de bulle « Épuisé » : la règle « un produit épuisé n'est jamais annoncé » est gardée.
- Page boutique `/s/` : même place réservée sous l'en-tête.
- `scripts/captures_fil_vente.py` décrit l'ancienne pile (`.hf-feed-welcome`, opacité) :
  à mettre à jour s'il resert.
- Essai local à 360 px : bulle « Plus que 1 · Robe » affichée, aucun élément recouvert,
  aucune erreur en console.
