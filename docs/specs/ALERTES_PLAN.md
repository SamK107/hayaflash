# Alertes d'inscription : plan d'exécution

> Exécution en ligne (superpowers:executing-plans), TDD, un commit par tâche. Aucun push, merge ni déploiement.

**Goal:** tracer, qualifier et signaler chaque inscription de boutique, et signaler les essais partenaires échus.

**Architecture:** deux champs sur `SellerProfile` ; un service `accounts/services/signup.py` (origine, audit,
alerte, chiffres) appelé par l'inscription, l'admin et le pilotage ; une tâche Celery `accounts/tasks.py`.

**Tech Stack:** Django 5.2, Celery, tests `pytest --ds=config.settings.test`.

**Spec:** `docs/specs/ALERTES_SPEC.md`

## État actuel

Les 7 tâches sont terminées. Branche prête pour relecture ; aucun push, merge ni déploiement.

## Global Constraints

- Lint : `ruff check . --select E,F,W --ignore E501`. Aucun contrôle CI abaissé ; couverture 60 / 88 inchangée.
- Aucun test existant d'inscription, d'attribution, de limite de débit ou de honeypot n'a ses attentes modifiées.
- Journaux et e-mail sans téléphone ni mot de passe.
- Fichier compose, CGU et documents partenaires non modifiés.
- Templates : réutiliser des classes Tailwind déjà présentes (CSS compilé) ; aucun script inline.

## Review Focus

1. Redis ou SMTP en panne à l'inscription : compte créé, redirection 302 (tâche 3).
2. Erreur de base pendant l'audit ou la recherche d'invitation : la transaction du compte survit sous PostgreSQL, grâce au point de sauvegarde (tâche 2).
3. Nom commercial avec retour à la ligne (POST forgé) : l'e-mail part quand même, sujet sur une ligne (tâche 3).
4. `?origine=xxx` ou filtre combiné à `?q=` et `?ordre=recent` : pas d'erreur, filtres conservés (tâche 4).
5. « Prise en charge » rejouée sur une boutique déjà traitée : date inchangée, pas de seconde ligne d'audit (tâche 4).

---

### Tâche 1 : origine et prise en charge (modèle, migrations)

- [x] Fait (141bfdd)

**Files:** `accounts/models.py` ; `accounts/migrations/0010_sellerprofile_signup_origin.py`,
`0011_backfill_signup_origin.py` ; Test `accounts/tests_signup_origin_migration.py`.

**Produces:** `accounts.models.SignupOrigin` (TextChoices `DIRECT, PARTNER_LINK, PARTNER_CODE, RESELLER_INVITE, TEAM, UNKNOWN`) ;
`SellerProfile.signup_origin` (`max_length=20`, `default` et `db_default` = `unknown`, `db_index`) ;
`SellerProfile.handled_at` (`null`, `blank`).

- [ ] Test (MigrationExecutor, modèle de `partners/tests_migration_0004.py`) : depuis `accounts 0009`, trois boutiques avec `Referral` `link`/`code`/`manual` + une sans ; après `0011` : `partner_link`, `partner_code`, `unknown`, `unknown` ; retour à `0009` sans erreur.
- [ ] Rouge, puis modèle + `makemigrations accounts` + migration de données `RunPython(forward, noop)` dépendant de `partners 0004`.
- [ ] Vert, `makemigrations --check --dry-run`, commit.

### Tâche 2 : origine sur chaque chemin et audit à l'inscription (P1, P2 ; A1, A2, A3)

- [x] Fait (fd5c723)

**Files:** `accounts/services/signup.py` (créé) ; `core/views.py` (`register_view`) ; `accounts/services/auth.py` ;
`accounts/admin.py` ; les trois commandes de seed ; Tests `accounts/tests_signup_registration.py`,
ajouts dans `core/tests_seed_marche_demo.py`, `distrib/tests_seed_demo.py`, `partners/tests_seed.py`.

**Produces:**
- `PROSPECT_ORIGINS: tuple[str, ...]`
- `resolve_signup_origin(*, referral, phone: str) -> str` : ne lève jamais.
- `record_signup(seller, *, referral, request) -> None` : pose l'origine puis écrit `seller.registered` ; ne lève jamais.

- [ ] Tests : inscription directe, par code, par cookie, avec invitation en attente (`DISTRIB_ENABLED=True`), invitation ignorée si Distrib coupé, partenaire prioritaire sur invitation ; exactement une ligne d'audit, métadonnées exactes, ni numéro ni mot de passe dans `json.dumps(metadata)` ; `audit` qui lève `RuntimeError` puis une vraie erreur SQL → 302 et compte créé ; recherche d'invitation qui lève → `direct` ; `register_user` → `direct` ; admin ajout boutique et inline utilisateur → `team` ; chaque seed → toutes ses boutiques `team`.
- [ ] Rouge, implémentation (points de sauvegarde `transaction.atomic()` dans chaque `try`), vert, non-régression `core/tests_register_security.py core/tests_honeypot.py core/tests_auth_rate_limit.py core/tests_legal.py partners/tests_attribution.py partners/tests_no_partner.py`, commit.

### Tâche 3 : alerte e-mail (P5 ; A2, A8)

- [x] Fait (8df8b4c)

**Files:** `config/settings/_team_alerts.py` (créé) ; `config/settings/base.py`, `test.py` ; `accounts/tasks.py` (créé) ;
`accounts/services/signup.py` ; `core/views.py` ; Test `accounts/tests_signup_alert.py`.

**Produces:**
- `parse_email_list(raw: str) -> list[str]`
- tâche `notify_team_new_signup(seller_id: int, shop_url: str)` nommée `accounts.notify_team_new_signup`, `ignore_result=True`
- `schedule_team_alert(seller, *, request) -> None` : `transaction.on_commit` puis `apply_async(retry=False)` ; ne lève jamais.

- [ ] Tests (`captureOnCommitCallbacks(execute=True)`) : liste vide → aucun e-mail ; renseignée → un seul e-mail, rien avant le commit ; sujet et corps exacts, sans numéro ni mot de passe ; partenaire nommé ; `HAYAFLASH_PUBLIC_BASE_URL` renseigné prime, vide → hôte de la requête ; `send_mail` qui lève → 302, journal sans donnée personnelle ; `apply_async` qui lève → 302 ; nom avec `\n` → sujet sur une ligne ; inscription refusée → aucun e-mail ; `parse_email_list(" a@x.ml, ,b@x.ml ")`.
- [ ] Rouge, implémentation, vert, commit.

### Tâche 4 : admin, tuile, liste (P3, P4 ; A5, A6, A7)

- [x] Fait (5aafd3d)

**Files:** `accounts/admin.py` ; `accounts/services/signup.py` ; `analytics/services/monthly_report.py` ; `core/views.py` ;
`templates/core/platform_admin.html`, `platform_admin_shops.html` ; Test `accounts/tests_signup_pilotage.py`.

**Produces:**
- `to_handle_q() -> Q`
- `signup_summary(*, now=None) -> dict` : `{"total": int, "by_origin": [{"key","label","count"}] (4 entrées), "to_handle": int}`
- `mark_handled(sellers, *, actor, request=None) -> int`
- `list_shops(*, search="", newest_first=False, origin="")`, lignes avec `origin_label`

- [ ] Tests : tuile (fenêtre de 7 jours, `team`/`unknown` exclus, à prendre en charge sans limite d'ancienneté, traitées exclues) ; action d'admin via POST sur la liste → `handled_at`, audit `seller.handled`, compteur en baisse, rejeu sans effet ; compte staff sans permission de modification refusé ; filtre « À prendre en charge » ; colonne Origine, filtre, valeur inconnue ignorée, `ordre=recent` et `q` conservés dans les liens ; non-staff redirigé.
- [ ] Rouge, implémentation, vert, non-régression `analytics core/tests*platform* accounts`, commit.

### Tâche 5 : alerte « essai échu » (P6 ; A9)

- [x] Fait (636b44b)

**Files:** `partners/services/reporting.py` ; `templates/partners/dashboard.html` ; Test `partners/tests_alert_trial_expired.py`.

- [ ] Tests : essai actif échu hier → listé, compté, lien vers la fiche ; échéance aujourd'hui → rien ; phase contrat avec `trial_end` passé → rien ; essai en pause → rien.
- [ ] Rouge, implémentation, vert, commit.

### Tâche 6 : documentation et registre (P7 ; A12)

- [x] Fait (92b973c)

**Files:** `.env.example` ; `docs/RUNBOOK_JOUR_J.md` ; `docs/releases/v1.0.0-rc1.md` (F-179) ; `docs/CODEBASE_STATUS.md` ;
`CLAUDE.md` ; `docs/releases/reports/pending/JOURNAL_ALERTES.md` ; brief et spec.

- [ ] Rédiger (variable dans le `.env` du serveur, procédure « chaque matin »), commit.

### Tâche 7 : vérifications finales (A10, A11)

- [x] Fait (7c4a756)

- [ ] Suite complète avec couverture, ruff exact, bandit, pip-audit, gitleaks, `check --deploy` : commandes reprises des workflows ; ce qui n'est pas exécutable ici (PostgreSQL, gitleaks absent) est déclaré non vérifié.
- [ ] Relecture du diff, journal complété, commit.
