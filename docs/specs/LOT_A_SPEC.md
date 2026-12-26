# Lot A — Commission vente par vente + note de la cliente (SPEC)

26/12/2026. Source : `Claude outputs/PROMPT_MACRO_HayaFlash.md` (Lot A). Branche `task/commission-maison-note`.
Plan : `LOT_A_PLAN.md`. Aucun code écrit à ce stade.

## 1. Constats (code lu)

### 1.1 Chemins qui fixent la commission
Un seul calcul : `distrib/services/commission.py:22-30` (`commission_for` : `min(max(6 %, commission_min), commission_max)` ; facturable si `pilot_until` vide ou dépassé).
Un seul écrivain d'un montant non nul : `_mark_paid`, `distrib/services/settlement.py:229-239`, appelé par :

| Chemin | Référence |
|---|---|
| « Livré et payé » du grossiste (`distributor_confirm` → `confirm_paid`) | `settlement.py:242-263` |
| Confirmation automatique 72 h (`auto_confirm_due`) | `settlement.py:266-295` |
| Confirmation par la cliente | `distrib/services/receipts.py:220` |
| Correction staff vers « Livré et payé » (`staff_correct`) | `settlement.py:365-367` |
| Jeu de démo (`confirm_paid`) | `distrib/management/commands/seed_demo_distrib.py:775` |

Mises à zéro : annulation (`settlement.py:120-121`, `162-163`), correction staff vers un autre statut (`373-374`).
**Hors service** : l'admin Django `DistribSettlementAdmin` (`distrib/admin.py:131`) laisse `commission_amount`, `commission_billable` et `status` saisissables à la main.

### 1.2 Qui vend
`SellerProfile.is_house_shop` : `accounts/models.py:155-161`. Le code distrib ne le lit nulle part.
La boutique d'une ligne est `line.imported_product.product.owner` (toujours présent). `invite.seller` est remis à vide à la réinvitation (`distrib/services/invites.py:41`) : ne pas s'en servir.

### 1.3 Écrans et textes
- Carte grossiste : `templates/distrib/_orders_live.html:21-22` (« Commission offerte (période d'essai) » dès que non facturable). Adresse ligne 12.
- Relevés : `templates/distrib/statements.html:77` (encours + promesse d'essai si `pilot_until`, même passée).
- Accueil (`_home_live.html`), pilotage (`pilotage/_live.html`), stock : encours et plafond seulement, aucune commission par ligne. Ils restent justes sans changement.
- Création d'un grossiste : `distrib/forms.py:58-67` (initial « aujourd'hui + 60 jours », libellés d'essai) ; `views_pilotage.py:67` et `services/distributors.py:62-63` transmettent la date.
- Admin : `distrib/admin.py:61,69-71` (grossiste), `132-135` (suivi). Modèle : `distrib/models.py:44-54`.

### 1.4 Note de la cliente
`Delivery.delivery_notes` : `delivery/models.py:56`, bornée et nettoyée (`delivery/services/validation.py:94-108`), saisie par le tiroir de `/f/` (`static/js/hf-public.js:270`) et par `/order/`.
La vue grossiste charge déjà `order__delivery` (`distrib/views_orders.py:78-85`) et n'affiche que l'adresse (ligne 106). La note n'est montrée nulle part au grossiste.

### 1.5 Plafonds
- Encours de commission : somme des lignes `paid_confirmed` facturables moins les règlements (`distrib/services/ceilings.py:53-64`).
- **Signalement demandé : OUI, le plafond de commission atteint bloque aussi les boutiques maison.** `allocation_block_reason` (`ceilings.py:86-92`) teste `commission_level(distributor)`, global au grossiste : import et allocation refusés à toutes les boutiques, maison comprise (`allocation.py:63`). Non modifié.
- Le plafond de marges par revendeur s'applique aussi aux boutiques maison (marges à verser à HayaFlash). Non modifié.

## 2. Comportement attendu (interrupteur activé)

1. Vente d'une boutique maison : commission **0**, **non facturable**, quel que soit le chemin (§1.1), correction staff comprise. L'admin refuse la saisie d'une commission non nulle **nouvelle ou modifiée** sur une ligne maison (une ancienne ligne reste modifiable sur ses autres champs).
2. Autre boutique, montant de la ligne `sale_amount` : minimum = `commission_min_small` (100) si `sale_amount < commission_small_threshold` (3 000), sinon `commission_min` (250). Puis `min(max(arrondi(6 %), minimum), commission_max)`.
   Exemples : 1 000 → 100 ; 2 999 → **180** (les 6 % dépassent 100) ; 3 000 → 250 ; 40 000 → 1 500.
3. `pilot_until` : vide par défaut. Une date enregistrée reste respectée (montant calculé, non facturable jusqu'à cette date incluse).
4. Carte grossiste, ligne confirmée : facturable → « commission X FCFA » (une ancienne commission facturée reste affichée, même maison) ; boutique maison ou montant 0 → « Aucune commission » ; sinon → « Commission offerte (période d'essai) ».
5. Relevés : la promesse d'essai n'est affichée que si `pilot_until` ≥ aujourd'hui.
6. Admin suivi : colonne « Boutique maison ».
7. Règle appliquée **à la confirmation** (comme aujourd'hui) : le drapeau maison et le barème sont lus à cet instant. Une ligne commandée avant l'activation et confirmée après suit la nouvelle règle.
8. Note (second interrupteur) : « Note de la cliente : … » sur la carte si non vide après `strip`, échappée par le gabarit, sans requête en plus, seulement sur les lignes du grossiste connecté. Code à 4 chiffres toujours absent.

Inchangés : abonnements, FREE 3 ventes/mois, versement hebdomadaire, délai, plafonds, prix minimum, allocations, relevés (marges), `create_order()`.

## 3. Migration, interrupteurs, retour arrière

- `distrib/0002` additive : `commission_small_threshold` (FCFA, 3000) et `commission_min_small` (FCFA, 100), avec `default` **et `db_default`** (l'ancien code peut encore créer un grossiste après retour arrière). `AlterField` de libellé/aide sur `pilot_until` (aucun SQL). Aucune donnée réécrite.
- `DISTRIB_COMMISSION_V2_ENABLED` (barème, maison, essai, textes) et `DISTRIB_CLIENT_NOTE_ENABLED` (note), **faux par défaut**. Sans effet si `DISTRIB_ENABLED` est faux. Aucun changement Docker (`env_file: .env`) ni dépendance.
- Coupé = comportement actuel à l'identique (dont les 60 jours proposés). Migration appliquée sans effet.
- Retour arrière : remettre à `false` et redémarrer `web`, `worker`, `beat`. Les lignes confirmées pendant l'activation **gardent** leur montant (aucun recalcul). Retour d'image possible sans annuler la migration.
- Activation : après lecture de l'inventaire (§5), sur ordre du mainteneur.

## 4. Écarts entre le prompt et le code

1. « distrib/settlement.py et autres » : le montant passe par un seul point (`_mark_paid`), mais l'admin permet de le saisir à la main (§1.1) : garde ajoutée.
2. « 2 999 F » n'exerce pas le petit minimum (180 > 100). Les tests ajoutent 1 000 F → 100.
3. « commission_min actuel » : 250 par défaut mais réglable, y compris à 0 (SPEC_03 §15.7) ; un grossiste réglé autrement garde sa valeur au-dessus du seuil. Rien n'empêche petit minimum > minimum.
4. « À la charge du grossiste » par vente : le code calcule **par ligne de suivi** (un article par commande). Conservé.
5. Le prompt demande à ce lot de mettre à jour la gouvernance ; `MACRO_PLAN.md` réserve `CLAUDE.md`, `EXECUTION_V2`, `ROADMAP`, `SPEC_03`, `SPEC_06` au pilote. Retenu : le lot écrit `distrib/README.md`, `STAGING_CHECKLIST.md` et le texte proposé pour le reste dans son journal.
6. Base : le prompt impose `origin/integration/spec06-fil`, depuis fusionnée dans `main` (PR 120) ; aucun écart de contenu constaté le 26/12. Refaire `git fetch` avant de créer la branche.
7. `seed_demo_distrib` calibre son encours sur l'ancien barème : inchangé interrupteur coupé ; ses montants diffèrent interrupteur activé (hors lot).

## 5. Inventaire avant activation (aucune base distante interrogée)

Commande en lecture seule à créer : `python manage.py lister_commission_lot_a`, lancée par le mainteneur. Aucune écriture, aucun téléphone ni nom de cliente.
- **Dates d'essai** : `Distributor.objects.filter(pilot_until__isnull=False)` → id, nom commercial, date, « en cours » ou « passée ».
- **Lignes réglées concernées** (`status=paid_confirmed`, `commission_amount > 0`) :
  a) `imported_product__product__owner__is_house_shop=True` ;
  b) hors maison, `sale_amount < commission_small_threshold` et montant différent du nouveau barème.
  Colonnes : ligne, grossiste, code boutique, date, vente, commission enregistrée, nouveau barème, facturable.
Les règlements (`DistribPayment`) sont globaux : on ne peut pas dire quelle ligne est « payée ».
Avant déploiement, le même filtre peut être collé dans `manage.py shell` (champs existants, seuil 3000 en dur).
Limite : `is_house_shop` n'a pas d'historique ; la liste reflète le marquage actuel.

## 6. Questions métier (à trancher avant de coder)

1. Lignes maison **déjà facturables** : restent-elles dans l'encours (elles peuvent bloquer toutes les allocations), ou les soldez-vous par un règlement manuel au pilotage ? Proposé : liste, puis votre décision, sans automatisme.
2. Une ancienne ligne annulée puis re-confirmée par le staff est recalculée au nouveau barème. Accepté ?
3. Le plafond de commission atteint à cause d'autres revendeurs doit-il continuer à bloquer les boutiques maison (§1.5) ?
4. Commande mêlant les articles de deux grossistes : la note (comme l'adresse aujourd'hui) est vue par les deux. Accepté ?
5. Revendeur révoqué qui écoule un article importé : toujours 6 % (comportement actuel). Confirmé ?
6. Seuil et petit minimum réglables dans l'admin seulement (pas dans le formulaire de création) : suffisant ?
7. Interrupteurs faux par défaut, deux séparés : d'accord ?

## 7. Textes devenus faux à l'activation (non modifiés ici)

| Fichier | Passage |
|---|---|
| `SPEC_03` | §3 l.52-53 ; §5.5 l.144-151 ; test 10 l.230 ; mise en production l.250 (« pilote 2 mois, commission 0 ») ; §15.7 l.459-464 ; test 20 l.528 ; contrat l.560 |
| `SPEC_06` | F2 : aucune règle de commission (ajouter R-M5 « aucune commission ») |
| `ROADMAP_V2_V3` | l.99-102 (« pilote 2 mois à 0 % », « minimum ~250–300 FCFA ») |
| `distrib/README.md` | l.260 et l.291 |
| `distrib/STAGING_CHECKLIST.md` | l.27, l.63 (contrat), l.64 |
| `EXECUTION_V2`, `CLAUDE.md` | rien de faux ; ajouter la décision et le tableau |
| Contrat grossiste signé (hors dépôt) | « offerte pendant l'essai », minimum : à vérifier avant activation |

- **CGU** (`templates/core/legal/terms.html`) : aucun passage devenu faux (ni commission, ni essai, ni grossiste).
- **Politique de confidentialité** (`templates/core/legal/privacy.html:86-95`) : la liste des destinataires ne cite pas le grossiste, qui reçoit déjà nom, téléphone et adresse ; la note s'y ajoute. Lacune antérieure à faire relire. Non modifiée.

Tableau à reporter dans la gouvernance :

| Qui vend | Commission (grossiste) | Abonnement (vendeur) |
|---|---|---|
| Boutique maison | Aucune (marge revente − gros) | Aucun |
| Revendeur d'un grossiste | 6 %, min. 100 F sous 3 000 F sinon 250 F, max. 1 500 F | Plans actuels, 3 ventes gratuites/mois |
| Vendeur indépendant | Aucune | Plans actuels |

## 8. Réponses validées par Alex (26/12) — font foi sur les § 2 à 6

Les sept réponses proposées sont acceptées : (1) lignes maison déjà facturables : les lister, soldées à la main,
aucun automatisme ; (2) ligne re-confirmée par l'équipe recalculée au nouveau barème ; (3) plafond de commission
inchangé, boutiques maison comprises ; (4) note visible des deux grossistes d'une commande mixte ; (5) revendeur
révoqué : toujours 6 % ; (6) seuil et petit minimum dans l'admin seulement ; (7) deux interrupteurs, coupés.
