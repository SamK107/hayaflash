# Journal de reprise : macro-tâche (lots A, B, C, D)

Reprise : lire ce fichier, `docs/specs/MACRO_PLAN.md` et `git log --oneline -15`.
Contenu des lots : `C:\projets\hayaflash\Claude outputs\PROMPT_MACRO_HayaFlash.md` (ignoré par git).

## Branches et worktrees

| Travail | Branche | Worktree |
|---|---|---|
| Plan, specs, journal | `task/macro-specs` | `C:\projets\hf-macro-specs` |
| F-247 | `task/f247-double-commande` | `C:\projets\hf-f247` |

Base commune : `origin/integration/spec06-fil` = `9f0d75f` (même contenu que `main` `7ede99d`).

## Fait

- 25/12 : recette de décembre validée par Alex, gouvernance à jour (F-249).
- 25/12 : plan approuvé avec 5 conditions.

## En cours

- Étape 0 : specs et plans A, B, C, D écrits et commités (F-250, F-251 ajoutés au suivi).
- F-247 : relecture faite, 4 causes de doublon ou de perte à corriger ; correction en cours, tests en cours.
- F-247 corrigé et commité (`0482199`, branche `task/f247-double-commande`) : test reproduisant
  la double commande d'abord en échec (2 commandes au lieu d'1), puis vert ; 446 tests
  orders/analytics/CSP ; aucun fichier commun avec `4702bd6`. Suite complète en cours ; essai
  dans un vrai navigateur à faire.
- Limite connue F-247 : après une réponse perdue, modifier seulement l'adresse ou la note puis
  réappuyer renvoie la commande déjà créée, avec l'ancienne adresse.

## À faire

- Specs C et D ; relecture ; arrêt 1.
