# Boutiques maison : réglages et exploitation quotidienne

28/12/2026. Trois boutiques maison, une par rayon : nom « Haya Sélection [Rayon] », badge « Haya Boutique »
(le badge reste à développer, F-257). Gestes écrits d'après la lecture du code, **pas encore rejoués** :
les vérifier sur staging avec une commande d'essai avant la première vraie vente.

## 1. Avant la première commande (une fois par boutique)

1. Admin « Vendeurs » : cocher **Boutique maison**. Numéro fictif de la plage `+223 01 00 00 00` à `+223 01 00 99 99`.
2. Admin « Abonnements » : ouvrir la ligne de la boutique (ou « Ajouter »), **Plan = Pro**, **« Expire le » vide**,
   enregistrer.
   - Ne pas utiliser « [Simulation] Plan Pro » : il expire après 90 jours. « Gratuit perpétuel » limite à 3 ventes par mois.
   - Admin « Configuration des plans » : la ligne Pro doit afficher des ventes par mois « Illimité ».
   - Aucun paiement n'est créé : rien n'entre dans le chiffre d'affaires. La boutique est comptée dans les
     abonnements « Pro ».
   - Restent valables : 3 ventes par jour, 2 heures par vente.
3. Chaque grossiste invite le numéro de la boutique ; l'équipe accepte depuis la boutique.
4. Laisser `CLIENT_CONFIRMATION_AUTO_CANCEL` coupé : activé, il annule aussi une commande déjà confirmée par
   l'équipe si la cliente ne confirme pas à temps.

## 2. Confirmer les commandes (moins de 48 h)

Une commande « En attente » depuis plus de 48 h est annulée automatiquement et son stock rendu. La confirmation
par la cliente et « Livré et payé » du grossiste **n'empêchent pas** cette annulation.

| Point | Règle |
|---|---|
| Qui | Une personne responsable et une suppléante, nommées ci-dessous |
| Quand | Deux passages par jour, matin et soir, dont un après la plage de vente du soir. Aucune commande ne doit rester « En attente » plus de 24 h (marge de sécurité) |
| Comment | Se connecter à la boutique, « Commandes » (`/orders/seller/dashboard/`), **Confirmer** |
| Alerte | **Aucune** : rien n'est envoyé à une boutique maison. C'est un contrôle manuel, pour les trois boutiques |
| Ensuite | Prévenir le grossiste que la commande est à livrer. Vente refusée par la cliente avant livraison : **Annuler** dans la boutique |

Responsable : ______  Suppléante : ______

Confirmer démarre aussi le délai de 72 h après lequel la ligne du grossiste est réputée livrée et payée. Si la
livraison échoue, le grossiste doit déclarer « Pas livré » avant.

## 3. Commande annulée alors qu'elle a été livrée

Ne pas repasser la commande (le stock serait retiré deux fois) et ne pas changer son statut dans l'admin (cela ne
rattrape ni le stock ni le suivi du grossiste). La commande reste « Annulée ». Noter la date, le numéro de commande,
la cause et les gestes faits.

1. Obtenir la preuve de livraison et d'encaissement (grossiste, puis cliente).
2. **Stock** (toujours nécessaire) : admin « Produits », produit de la boutique, retirer la quantité livrée du
   **stock disponible** seulement. Le faire hors vente en cours sur ce produit. Ce geste ne laisse pas de
   mouvement de stock : la note écrite en tient lieu.
3. **Ligne du grossiste** (admin « Suivis de vente ») :
   - Déjà « Livré et payé » (le grossiste avait confirmé) : ne rien changer. La marge reste due. Le signal de
     conflit au pilotage est normal.
   - « Annulé » : passer à **« Livré et payé »**, « confirmée le » = maintenant, **source de confirmation vide**
     (avec « Automatique », la ligne serait ré-annulée), commission 0 non facturable. Vérifier que la marge vaut
     vente − prix de gros. La ligne entrera dans le relevé du lundi suivant ; un signal de conflit apparaît au
     pilotage, c'est attendu.
   - Le pilotage ne propose pas cette correction pour une ligne annulée sans signal (F-254) : d'où le passage
     par l'admin, qui n'écrit pas au journal des corrections.
4. Commande pas encore livrée au moment où l'annulation est vue : dire au grossiste de ne pas livrer, puis
   recontacter la cliente.

## 4. Reversement de la marge

Le grossiste règle chaque relevé hebdomadaire sur le **numéro Orange Money de HayaFlash convenu par écrit** avec
lui (aucun numéro n'est affiché à l'écran, aucun appel à Orange). Il saisit la référence et appuie sur « Payé ».

Dans les **72 h**, se connecter à chaque boutique maison, « Mes gains » : vérifier la réception sur le compte Orange
Money, puis accepter ou contester. **Sans réponse, le versement est accepté d'office.**

Au-delà de 10 000 FCFA dus pour une boutique, ses nouveaux imports et allocations sont bloqués (pas ses ventes).

## 5. Évolution possible (non décidée)

Confirmation de la commande par le grossiste, pour les seules boutiques maison. Elle demande du code et une
révision de SPEC_03, qui interdit aujourd'hui à Distrib d'écrire dans les commandes.
