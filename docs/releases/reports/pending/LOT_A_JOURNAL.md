# Lot A — journal (commission 6 % des boutiques maison, note de la cliente)

Branche `task/commission-maison-note`. Spec `docs/specs/LOT_A_SPEC.md` (§8 fait foi), plan `LOT_A_PLAN.md`.
(Le plan nomme ce journal `JOURNAL_LOT_A.md` ; la consigne de lancement : `LOT_A_JOURNAL.md`, retenue.)

## Fait
- T1 interrupteurs `DISTRIB_COMMISSION_V2_ENABLED` et `DISTRIB_CLIENT_NOTE_ENABLED`, coupés.
- T2 champs `commission_small_threshold` / `commission_min_small`, migration `distrib/0002` additive.
- T3 barème et boutique maison (`commission.py`, `_mark_paid`).
- T4 tests : plafonds et relevés inchangés.
- T5 plus d'essai proposé par défaut (interrupteur activé).
- T6 carte grossiste et relevés (textes spec §2.4-2.5).
- T7 admin : garde boutique maison (montant nouveau, modifié ou rendu facturable), colonne, seuils.
- T8 note de la cliente.
- T9 commande `lister_commission_lot_a` (lecture seule).
- T10 documentation (`distrib/README.md`, `STAGING_CHECKLIST.md`), textes proposés ci-dessous.

- Vérifications finales : ruff propre ; `check` sans problème ; aucune migration manquante. Suite complète
  (26/12, 857 s) : 3103 réussis, 10 ignorés, 2 échecs dans `partners/tests_grossiste_admin.py` (données de
  formulaire d'admin sans les deux nouveaux champs) ; les deux champs ajoutés au jeu de données du test, puis
  `partners/tests_grossiste_admin.py` + `distrib` : 421 réussis, 1 ignoré (549 s). Suite complète non rejouée.

- Corrections après revue indépendante : produit sans propriétaire (`Product.owner` vide) toléré (page
  Commandes, confirmation, admin, inventaire) ; admin : déplacer une ligne facturable vers un produit de
  boutique maison est refusé ; montant 0 avec l'interrupteur activé : « Aucune commission » ; tests des défauts
  réels de `base.py` et du `db_default` (vérifiés en échec sur défaut volontairement cassé, puis restaurés).

- Suite complète rejouée après corrections : 3113 réussis, 10 ignorés, 781 sous-tests réussis, aucun échec
  (865,67 s) ; ruff, `check` et `makemigrations --check` propres.

## En cours
- Rien.

## À faire
- Reporter les textes proposés (pilote) ; activation sur ordre du mainteneur.

## Textes proposés (fichiers réservés au pilote, non modifiés)

### Tableau (à reporter)

| Qui vend | Commission (grossiste) | Abonnement (vendeur) |
|---|---|---|
| Boutique maison | Aucune (marge revente − gros) | Aucun |
| Revendeur d'un grossiste | 6 %, min. 100 F sous 3 000 F sinon 250 F, max. 1 500 F | Plans actuels, 3 ventes gratuites/mois |
| Vendeur indépendant | Aucune | Plans actuels |

### SPEC_03, avenant daté
> **Avenant B (26/12/2026), commission vente par vente** (interrupteur `DISTRIB_COMMISSION_V2_ENABLED`, faux
> par défaut ; remplace §5.5 et §15.7 quand il est activé). Aucune commission sur les ventes d'une boutique
> maison. Autres boutiques : 6 %, minimum 100 FCFA sous 3 000 FCFA sinon 250 FCFA, maximum 1 500 FCFA par
> ligne. Plus de période d'essai par défaut ; une date `pilot_until` déjà enregistrée reste respectée. Aucune
> ligne confirmée n'est recalculée. La note de la cliente est montrée au grossiste
> (`DISTRIB_CLIENT_NOTE_ENABLED`).

### SPEC_06, après R-M4
> - **R-M5.** Aucune commission HayaFlash sur les ventes d'une boutique maison (lot A,
>   `DISTRIB_COMMISSION_V2_ENABLED`).

### EXECUTION_V2 (décision)
> 26/12 : commission calculée vente par vente. Boutiques maison : aucune. Revendeur d'un grossiste : 6 %,
> min. 100 F sous 3 000 F sinon 250 F, max. 1 500 F. Vendeur indépendant : aucune. Fin de l'essai par défaut
> (dates promises respectées). Interrupteurs coupés jusqu'à ordre du mainteneur.

### ROADMAP_V2_V3 (l.99-102, « Argent »)
> Commission : 6 % par vente livrée et payée, minimum 100 F sous 3 000 F sinon 250 F, plafond 1 500 F ;
> aucune sur les boutiques maison ; plus de pilote à 0 % par défaut (lot A, sous interrupteur).

### CLAUDE.md (points clés)
> **Lot A (26/12)** : `DISTRIB_COMMISSION_V2_ENABLED` / `DISTRIB_CLIENT_NOTE_ENABLED` (faux par défaut).
> Commission : un seul calcul `distrib/services/commission.py`, un seul écrivain `_mark_paid` ; boutique maison
> = 0 non facturable ; petit minimum sous le seuil. Migration `distrib/0002`. Inventaire avant activation :
> `lister_commission_lot_a`.

## Points ouverts
- **`commission_min = 0` (décision d'Alex à venir, formule inchangée)** : un grossiste réglé sans minimum
  (SPEC_03 §15.7) se voit quand même appliquer `commission_min_small` (100) sous le seuil, donc un minimum
  plus élevé sur les petites ventes que sur les grandes.

## Signalements
- Le plafond de commission atteint bloque aussi l'import et l'allocation des boutiques maison (conservé, §8 point 3).
- Textes devenus faux à l'activation : liste en spec §7 (SPEC_03, ROADMAP, contrat grossiste hors dépôt).
- Politique de confidentialité (`templates/core/legal/privacy.html:86-95`) : le grossiste n'est pas cité parmi
  les destinataires ; la note s'ajoute à des données qu'il reçoit déjà. À faire relire. Non modifiée.
- `.env.example` non mis à jour (fichiers `.env*` interdits à la lecture) : y ajouter
  `DISTRIB_COMMISSION_V2_ENABLED=false` et `DISTRIB_CLIENT_NOTE_ENABLED=false`.
- `seed_demo_distrib` calibre son encours sur l'ancien barème : montants différents interrupteur activé.
- Admin : la garde porte sur la saisie d'une ligne ; les actions hors formulaire (shell) ne sont pas couvertes.

## Activation (mainteneur uniquement)
1. Avant déploiement (facultatif, image actuelle, `manage.py shell`, lecture seule) :
   ```python
   from distrib.models import DistribSettlement as L, Distributor as D
   print(list(D.objects.filter(pilot_until__isnull=False).values_list("id", "business_name", "pilot_until")))
   q = L.objects.filter(status="paid_confirmed", commission_amount__gt=0)
   cols = ("id", "distributor_id", "sale_amount", "commission_amount", "commission_billable")
   print(list(q.filter(imported_product__product__owner__is_house_shop=True).values_list(*cols)))
   print(list(q.filter(imported_product__product__owner__is_house_shop=False, sale_amount__lt=3000).values_list(*cols)))
   ```
2. Déployer (migration `distrib/0002`), interrupteurs coupés.
3. `python manage.py lister_commission_lot_a` ; lire la liste, vérifier le marquage des boutiques maison et le
   contrat grossiste ; solder à la main si nécessaire.
4. `.env` : interrupteur(s) à `true`, redémarrer `web`, `worker`, `beat`.

## Retour arrière
Interrupteurs à `false` + redémarrage `web`, `worker`, `beat`. Les lignes confirmées pendant l'activation
gardent leur montant. Retour à l'image précédente possible sans annuler la migration.
