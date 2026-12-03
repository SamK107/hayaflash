# Phase C : plan d'implémentation

> Exécution en ligne (`superpowers:executing-plans`), sans pause : demande du fondateur.

**But :** assainir CI, tests et registre, et traiter les retours de la recette B.
**Spec :** `docs/specs/C_SPEC.md`. **Brief :** `docs/specs/C_BRIEF.md`.
**Pile :** Django 5.2, pytest, PostgreSQL 16 (CI), GitHub Actions.

## État actuel

- 03/12/2026 : T1 à T12 terminées (dernier commit de tâche `5bf8593`). Aucun push, merge ni déploiement.
- Preuves (`JOURNAL_C.md`) : suite 2 569 réussis, 0 échec ; PostgreSQL ciblés 66 ; ruff, check, migrations OK.
- Cases cochées après coup d'après commits et journal ; les étapes « Rouge » n'ont pas été rejouées.
- Rejoué à cette mise à jour : tests bash (26 réussis, PowerShell et Git Bash), I001, lignes F-170 à F-172.
- Non codé : point 1 du brief (« Mon stock » non défini, Studio après).
- Non vérifié : effet sur la durée de la CI (prochain run) ; F-171 laissé à 🔄.
- Mineurs non traités : voir « Relecture finale » du journal. Questions ouvertes : `C_SPEC.md`.
- Suite : intégration de la branche, sur ordre explicite d'Alex seulement.

## Contraintes globales

- Worktree `C:\projets\hf-phase-c`, branche `task/c-distrib-nettoyage`. Aucun push, merge, déploiement, accès distant au serveur.
- Python : `C:\projets\hayaflash\.venv\Scripts\python.exe`. Tests ciblés `pytest --ds=config.settings.test` ; une seule suite complète à la fin.
- Lint : `ruff check . --select E,F,W --ignore E501`. Aucun seuil de CI abaissé, aucune assertion relâchée.
- Montants FCFA entiers. CGU intouchées. Pas de script inline dans les templates.
- Commits atomiques, un par tâche, terminés par la ligne `Co-Authored-By`.

## Points à surveiller

1. Annulation admin d'une commande déjà expirée ou confirmée : refus, aucun mouvement de stock.
2. Suspendre, réactiver, suspendre, réactiver : deux prolongations, une par suspension, jamais cumulées.
3. Vente fermée puis nouvelle vente commençant dans la même minute : acceptée.
4. Compte inactif avec mauvais mot de passe : page identique à un numéro inconnu.
5. Machine sans bash utilisable : tests ignorés avec message, jamais en échec ; sous Linux, exécutés.

## Tâches

### T1. Horloge figée du jeu de démo (C1)
Fichier : `distrib/tests_seed_demo.py`.
- [x] Rouge : reproduire l'écart en exécutant le jeu à 23:59 puis 00:01 (essai jetable hors dépôt). (`96e99dd`)
- [x] `SeedDemoDistribTests.setUpClass` : `mock.patch("django.utils.timezone.now", return_value=FROZEN_NOW)`, `FROZEN_NOW` lu dans `HF_SEED_TEST_NOW` (ISO 8601), défaut `2026-11-04T12:00:00+00:00`. Assertions inchangées. (`96e99dd`)
- [x] Preuve : module vert avec `HF_SEED_TEST_NOW` = `2026-11-30T23:59:30+00:00` puis `2026-12-01T00:00:30+00:00`. Instants réellement rejoués : 29/11 23:59:30 et 30/11 00:00:30 (journal). (`96e99dd`)

### T2. Statistiques du planificateur en test PostgreSQL (C2)
Fichiers : créer `core/testing_pg.py`, `core/tests_testing_pg.py` ; modifier `conftest.py`.
Interface : `stabilize_planner_stats(connection) -> int` (nombre de tables traitées ; 0 hors PostgreSQL).
- [x] Rouge : test PostgreSQL « après préparation de la base, `orders_order` a `autovacuum_enabled=false` » et « une table à `reltuples=0` avec pages repasse à `-1` » ; test SQLite « renvoie 0 ». (`282f40d`)
- [x] Fixture de session `django_db_setup` surchargée dans `conftest.py`. (`282f40d`)
- [x] Vert sur `config.settings.test_pg` (conteneur local `hf-pg-test`) et `config.settings.test`. (`282f40d`)
- [x] Mesure avant/après sur un jeu de démo avec statistiques fausses. (`282f40d`)

### T3. Tests bash conditionnels (C3)
Fichiers : `core/tests_smoke_script.py`, `core/tests_deploy_nginx_recreate.py`.
Interface : `find_usable_bash() -> str | None` (jamais le lanceur de System32) ; `_find_bash()` s'appuie dessus.
- [x] Rouge : depuis PowerShell, 7 échecs (constaté). Test unitaire : `which` renvoie System32 et aucun candidat → `None`. (`299344e`)
- [x] `BASH = find_usable_bash()` ; message de `skipTest` : « aucun bash utilisable (Git Bash ou HF_TEST_BASH) ». (`299344e`)
- [x] Vert depuis PowerShell et depuis Git Bash. (`299344e`)

### T4. I001, journal d'audit, .gitignore, Celery (C4, C5, C7)
Fichiers : `partners/public_views.py`, `core/admin.py`, `.gitignore`, `config/settings/base.py` ; tests `core/tests_audit_admin.py`, `core/tests_gitignore.py`, `core/tests_celery_settings.py`.
- [x] Rouge : l'admin propose `delete_selected` et la page `core/auditlog/<id>/delete/` répond 200 pour un superutilisateur ; `git check-ignore --no-index` n'ignore pas `.env.prod.bak`, `app:` ; `CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP` absent de `config/settings/base.py`. (`6145818`, `45ac800`, `a3eac64`, `5870046`)
- [x] `has_delete_permission` renvoie faux ; motifs `.env.*`, `!.env.example`, `app:`, `results:`, `transport:` ; réglage à `True`. (`6145818`, `a3eac64`, `5870046`)
- [x] `ruff check --select I partners/public_views.py` vert. (`45ac800`)

### T5. Actions CI en Node 24 (C8)
Fichiers : `.github/workflows/{ci,deploy,deps-audit}.yml` ; test `core/tests_ci_actions.py`.
- [x] Vérifier par l'API GitHub (lecture) la dernière version et `runs.using` de chaque action employée. (`e0ae32a`)
- [x] Rouge : test « aucune référence aux majeures Node 20 listées ». (`e0ae32a`)
- [x] Monter les versions, seuils (`--cov-fail-under=60`, `--fail-under=88`) inchangés. (`e0ae32a`)

### T6. Registre (C6)
Fichier : `docs/releases/v1.0.0-rc1.md`.
- [x] Ligne F-171 (défaut kombu, preuve `JOURNAL_O.md`, `requirements.txt`) ; vérifier une seule ligne pour F-170, F-171, F-172. (`7bec38f`)

### T7. Annuler et libérer le stock (C11)
Fichiers : créer `orders/services/admin_cancel.py`, `templates/admin/orders/order/cancel_form.html`, `orders/tests_admin_cancel.py` ; modifier `orders/admin.py`.
Interface : `cancel_pending_order(order_id: int, *, actor, reason: str, ip: str | None = None) -> dict[int, int]` ; lève `AdminCancelError`.
- [x] Rouge : stock rendu et mouvement `RELEASE` ; second appel refusé, stock inchangé ; motif vide ou > 300 refusé ; statut confirmé refusé ; expiration avant/après sans double retour ; entrée `order.cancelled_by_admin` ; action d'admin (page puis application ; staff sans droit de modification : action absente). (`39410a3`)
- [x] Implémenter, vert. (`39410a3`)

### T8. Prolongation à la réactivation (C12)
Fichiers : créer `subscriptions/services/suspension_extension.py`, `subscriptions/tests_suspension_extension.py` ; modifier `accounts/services/suspension.py`.
Interface : `extend_after_suspension(shop, *, reactivation_log) -> datetime | None` (nouvelle échéance), appelée dans la transaction de réactivation.
- [x] Rouge : prolongation égale à la durée ; double réactivation refusée sans second ajout ; même suspension rejouée sans effet ; deux cycles ; aucun abonnement, gratuit, sans échéance, échu, créé après la suspension : aucun effet ; entrée `subscription.extended_after_suspension`. (`9013ede`)
- [x] Implémenter, vert, tests de suspension existants verts. (`9013ede`)

### T9. Fermer la vente libère le créneau (C13)
Fichiers : `flash_sales/models.py`, migration `flash_sales/0016_flashsale_closed_at.py`, `flash_sales/services/rules.py`, `flash_sales/tests_close_frees_slot.py`.
Interface : champ `closed_at` (nullable) ; `close_sale()` le pose ; `find_overlapping_sale` ignore une vente dont `closed_at` (à la minute) précède ou égale le début demandé.
- [x] Rouge : fermer puis créer aussitôt ; fermer puis ouvrir une vente programmée ; avant la fermeture, refus maintenu ; créneau commençant avant `closed_at` refusé ; statut avancé à `completed` : créneau toujours libre ; `end_time` inchangé ; limite 3 par jour inchangée. (`2645966`)
- [x] Implémenter, vert, `tests_overlap.py` inchangé et vert, `makemigrations --check`. (`2645966`)

### T10. Compte inactif à la connexion (C14)
Fichiers : `accounts/backends.py`, `core/views.py`, `accounts/tests_login_inactive.py`.
Interface : attribut de requête `hf_inactive_login`. Message : « Votre compte n'est pas encore actif. Contactez le support HayaFlash sur WhatsApp depuis votre numéro inscrit. »
- [x] Rouge : bon mot de passe + inactif → message ; mauvais mot de passe + inactif, numéro inconnu → message générique seul ; un seul calcul de hachage par backend en plus de rien (même nombre d'appels qu'aujourd'hui) ; numéro non vérifié et actif : connexion réussie. (`6fd0485`)
- [x] Implémenter, vert. (`6fd0485`)

### T11. Runbook staging `/media/` (C15)
Fichier : `docs/releases/STAGING_V2_RUNBOOK.md`.
- [x] Constat, correction proposée, vérification, retour arrière ; aucun serveur touché. (`9609843`)

### T12. Vérification et rapport (C10)
- [x] `ruff` (commande CI), `manage.py check`, `makemigrations --check`. (`5bf8593`)
- [x] Suite complète une fois, avec couverture et `--durations=20` ; comparer à la couverture du dernier run CI de `main`. (`5bf8593`)
- [x] `CLAUDE.md` (champ `closed_at`, autovacuum de test), `JOURNAL_C.md` (section ajoutée, l'ancienne conservée). (`6689ba7`, `5bf8593`)
