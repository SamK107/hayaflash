# Plan d'exécution de la macro-tâche HayaFlash (25/12/2026)

Références : `Claude outputs/PROMPT_MACRO_HayaFlash.md` (contenu des lots),
`docs/EXECUTION_V2.md` § 1 (règles d'arrêt a à g). Ce plan remplace
`CONSIGNES_SESSIONS_HayaFlash.md` (une session par lot).

Les SPEC et PLAN détaillés de chaque lot (tâches TDD) sortent de la phase 0 ;
ce document ne fixe que l'ordre, le parallélisme, les arrêts et la sécurité.

## Organisation : un seul fil

- **Cette session pilote** et reste la seule session de fusion. Aucun relais entre sessions.
- Le code est écrit par des sous-agents (superpowers : `subagent-driven-development`,
  `test-driven-development`, `verification-before-completion`), un relecteur par tâche
  et une relecture de branche à la fin de chaque lot.
- Parallèle **seulement entre lots** sans fichier commun, chacun dans son worktree.
  Dans un lot, les tâches se suivent. Si la phase 0 révèle un fichier partagé, les lots
  concernés passent l'un après l'autre.

## Étapes

| Étape | Travaux (∥ = en parallèle) | Se termine par |
|---|---|---|
| 0 | Phase 0 : specs A, B, C, D (lecture seule) ∥ F-247 double commande | **Arrêt 1** |
| 1 | Lot A ∥ Lot B ∥ HayaStudio : reprise de `4702bd6` et F-229 (rien d'activé) | **Arrêt 2** |
| 2 | Lot D, sous-lots D1 → D4 | **Arrêt 3** |
| 3 | Lot C : saisie → commande → affichage → Distrib (interrupteur coupé) | **Arrêt 4** |

`4702bd6` ne touche que `studio/` : il est avancé à l'étape 1 (vérification en phase 0).

## Arrêts : ce que tu fais

| Arrêt | Ta validation |
|---|---|
| 1 | Specs et questions métier (dont le lien prix catalogue / prix promo, demandé avant D2) ; pousser et fusionner `task/macro-specs` puis F-247 |
| 2 | Relire les phrases du lot B et la liste des commissions déjà réglées ; pousser, fusionner ; déployer et essayer le staging |
| 3 | Relire les textes affichés ; pousser, fusionner ; staging |
| 4 | Pousser, fusionner ; staging ; décider de l'activation de `VARIANTS_ENABLED` |

En dehors de ces arrêts, le fil ne s'arrête que pour les règles a à g d'`EXECUTION_V2.md`.
**Changement par rapport au prompt** (approuvé le 25/12) : les arrêts entre sous-lots de C et D
deviennent des comptes rendus sans attente, **sauf un** dans le lot C, après la partie
« commande » : résultat et tests présentés à Alex avant de continuer.

La production, l'activation de HayaStudio et toute action VPS ne sont pas dans ce plan.

## Sécurité et conflits

1. Chaque branche part de `origin/integration/spec06-fil` après `git fetch`.
2. Aucun push, fusion, rebase ni déploiement par le fil : tu les lances. Si GitHub signale
   un conflit, je te donne la commande de mise à jour et je résous les fichiers.
3. Fichiers réservés au pilote (les lots n'y écrivent pas) : `CLAUDE.md`, `EXECUTION_V2.md`,
   `ROADMAP_V2_V3.md`, `SPEC_03`, `SPEC_06`, suivi de release. La gouvernance est mise à jour
   une fois par étape, à partir des journaux des lots. CGU jamais modifiées.
4. Feuille Tailwind (`static/vendor/tailwind/`) : un seul fichier pour tout le site. En cas de
   conflit, elle est reconstruite, jamais fusionnée à la main.
5. Migrations additives ; numéros vérifiés avant chaque fusion ; interrupteur par
   fonctionnalité et retour arrière décrit (exigence du prompt).
6. Une suite complète par lot ; rien n'est annoncé terminé sans sortie de test.
7. Deux sous-agents en parallèle au plus. Commit à chaque tâche terminée ; journal de reprise
   `docs/releases/reports/pending/JOURNAL_MACRO.md`.
8. HayaStudio reste désactivé. Tout changement Docker ou de dépendances est signalé à Alex
   avant d'être proposé au staging.
9. Coût élevé en jetons.

## État actuel

Voir `docs/releases/reports/pending/JOURNAL_MACRO.md` (sur `task/macro-specs`).
