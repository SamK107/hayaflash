# Journal du lot B (vente assistée, plages du marché)

Branche `task/vente-assistee`. Spec `docs/specs/LOT_B_SPEC.md` (§ 6 fait foi).

## Avancement

| Tâche | État |
|---|---|
| T1 Aperçus enregistrés | fait |
| T2 Phrases de titre | à faire |
| T3 bis Plages du marché | à faire |
| T3 Créneaux et valeurs par défaut | à faire |
| T4 Champ, migration, description | à faire |
| T5 Suivi des produits, marquage manuel | à faire |
| T6 Formulaire assisté | à faire |
| T7 Vue et interrupteur | à faire |
| T8 Écran mobile | à faire |
| T9 Refaire ma dernière vente | à faire |
| T10 Fin de lot | à faire |

## Décisions

- T1 : la perte des aperçus ne touchait que la création (à la modification, le formulaire écrivait déjà sur
  l'instance) ; `teasers` est tout de même passé explicitement aux deux services.
