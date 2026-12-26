# Lot A — journal (commission 6 % des boutiques maison, note de la cliente)

Branche `task/commission-maison-note`. Spec `docs/specs/LOT_A_SPEC.md` (§8 fait foi), plan `LOT_A_PLAN.md`.

## Fait
- T1 interrupteurs `DISTRIB_COMMISSION_V2_ENABLED` et `DISTRIB_CLIENT_NOTE_ENABLED`, coupés.
- T2 champs `commission_small_threshold` / `commission_min_small`, migration `distrib/0002` additive.
- T3 barème et boutique maison (`commission.py`, `_mark_paid`).
- T4 tests : plafonds et relevés inchangés.

## En cours
- T5 fin de l'essai par défaut.

## À faire
- T6 écrans ; T7 admin ; T8 note ; T9 inventaire ; T10 clôture.
