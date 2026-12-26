# Lot A — journal (commission 6 % des boutiques maison, note de la cliente)

Branche `task/commission-maison-note`. Spec `docs/specs/LOT_A_SPEC.md` (§8 fait foi), plan `LOT_A_PLAN.md`.

## Fait
- T1 interrupteurs `DISTRIB_COMMISSION_V2_ENABLED` et `DISTRIB_CLIENT_NOTE_ENABLED`, coupés.
- T2 champs `commission_small_threshold` / `commission_min_small`, migration `distrib/0002` additive.
- T3 barème et boutique maison (`commission.py`, `_mark_paid`).
- T4 tests : plafonds et relevés inchangés.
- T5 plus d'essai proposé par défaut (interrupteur activé).
- T6 carte grossiste et relevés (textes selon la spec §2.4-2.5).
- T7 admin : garde boutique maison, colonne, seuils.
- T8 note de la cliente (interrupteur séparé).
- T9 commande `lister_commission_lot_a` (lecture seule).

## En cours
- T10 documentation et clôture.

## À faire
- Rien d'autre après T10.
