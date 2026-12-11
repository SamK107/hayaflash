# Journal : décisions de recette F-190 à F-196 (10/12/2026)

Branche `task/decisions-recette`, partie de `task/form-paiement` (`cb00f2e`). Non poussée, non fusionnée. Aucune migration.

| Finding | Commit | Effet |
|---|---|---|
| F-194 | `08e4372` | « Déconnexion de tous les appareils » ferme les autres sessions ; idem au changement de mot de passe |
| F-195 | `637c5a3` | Sous le prix conseillé ou à perte : alerte et confirmation, prix normal comme promo |
| F-191 | `504f7ed` | Numéro de paiement sur l'accueil vendeur, « Modifier », aperçu côté cliente |
| F-196 | `3822903` | Premier bouton du tiroir : « Commander » |
| F-192 | `19eb18d` | Vente en cours : stock en hausse seulement ; terminée : lecture seule + « Dupliquer » |
| F-190 | `5cd51cc` | Boutique maison : plus d'offre payante |
| F-193 | `2d58f50` | Lien vers le catalogue du grossiste depuis la Publication rapide |

Vérification : suite complète 2814 passed, 9 skipped, 1 xfailed ; `ruff check . --select E,F,W --ignore E501` sans erreur (avant le dernier commit documentaire).
Aperçu local (base jetable) : accueil vendeur, confirmation de prix (400 puis 200), hausse de stock sur vente en cours.

Anciens tests adaptés : ceux qui modifiaient une vente en cours pour vérifier autre chose (verrous, droits, copie) portent maintenant sur une vente à venir.

## Ajustements du 11/12/2026

| Sujet | Commit | Effet |
|---|---|---|
| F-192 ajusté, F-201 | `ec59253` | En direct : ajout permis, produit commandé non retirable, « Masquer » permis sans commande ; une seule règle (`products/services/sale_lock.py`) pour vendeur, API et saisie assistée |
| Prix conseillé | `d22f3c9` | `OrderItem.advised_price_snapshot` (migration `orders/0009`, champ vide pour un produit de la boutique) rempli par `create_order`, jamais bloquant, seulement si `DISTRIB_ENABLED` |
| F-199 | `f8a22bb` | Marge négative affichée et signalée « Vente à perte » ; décision du mainteneur notée au suivi |
| F-200 | `69c7934` | Plus de « 12/8 » après une hausse de stock |

Les commandes passées avant la migration n'ont pas de prix conseillé figé : le futur rapport devra les ignorer (ou les compléter par une migration de données séparée, si tu le décides).

Nouveaux findings : F-199 à F-202.

## Proposition (non codée) : rapport grossiste « Ventes sous le prix conseillé »

- Page réservée au grossiste, dans son espace, 30 derniers jours par défaut.
- Une ligne par article vendu sous le prix conseillé : date, revendeuse, produit, quantité, prix payé, prix conseillé, écart ; les ventes sous le prix de gros marquées « à perte ».
- En tête : total par revendeuse (nombre d'articles, écart cumulé).
- Information seulement : aucun blocage ni sanction automatique.
- À prévoir : enregistrer le prix conseillé au moment de la vente (migration), sinon un changement ultérieur fausse l'historique.
