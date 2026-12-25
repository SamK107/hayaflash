# Journal : alertes d'inscription (F-179)

Branche `task/d-alertes-inscription` (base `origin/main` 25ce9c6). Aucun push, merge ni déploiement.
Spec `docs/specs/ALERTES_SPEC.md`, plan `docs/specs/ALERTES_PLAN.md`.

## Vérifications du 04/12/2026 (poste local)

| Contrôle | Résultat |
|---|---|
| Suite complète, `config.settings.test_pg` (PostgreSQL 16, conteneur local `hf-pg-test`) | 2627 passés, 2 ignorés (SQLite seulement), 1 xfail, **1 échec** (ci-dessous) |
| Couverture globale (seuil 60) | 97,37 % |
| Couverture modules critiques (seuil 88) | 92 % |
| `ruff check . --select E,F,W --ignore E501` | OK |
| `makemigrations --check --dry-run`, `check` | OK |
| `check --deploy --fail-level WARNING` (variables de la CI) | OK (2 contrôles déjà mis en silence) |
| bandit `-lll` | aucun constat bloquant |
| `pip-audit -r requirements.txt` | aucune vulnérabilité connue |
| gitleaks sur `25ce9c6..HEAD` (13 commits au moment du contrôle) | aucun secret |
| Redis arrêté (broker sur un port fermé, hors mode eager) | mise en file : retour sans exception en 0,5 s |
| Navigateur, serveur local et base SQLite jetable | tuile, liste avec colonne et filtre Origine, liste d'admin « À prendre en charge » affichés |

### L'échec

`flash_sales/tests_sms_disabled.py::SmsInactiveByDefaultTests::test_valeur_par_defaut_du_reglage_hors_tests` :
le sous-processus `python -I` ne voit pas les paquets installés dans le site utilisateur
(`ModuleNotFoundError: No module named 'celery'`). Même échec déjà consigné dans le registre (F-170),
vert en CI sur la PR #108. La même commande sans `-I` importe `base.py` et affiche `False`.

## Non vérifié

- CI GitHub réelle (rien n'a été poussé).
- Envoi SMTP réel et `.env` des serveurs ; présence de `TEAM_ALERT_EMAILS` / `EMAIL_*` dans le worker.
- Staging et production : aucune action.
- gitleaks sur tout l'historique.

## À contrôler à la fusion

- **Numéro de finding** : F-179 ici ; F-174 à F-178 sont pris par `task/gouvernance-maj`.
- **`HAYAFLASH_PUBLIC_BASE_URL`** est désormais lu par `base.py` : une valeur déjà présente dans un
  `.env` de serveur prend effet sur les liens de partage et QR codes.
- Migrations `accounts 0010` et `0011` : une autre branche ajoutant une migration `accounts` créera un
  conflit de numérotation.
- `integration/v2` était en retard de 36 commits sur la base de cette branche.
