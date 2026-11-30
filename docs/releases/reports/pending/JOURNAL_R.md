# JOURNAL R — Écarts de suspension de boutique (recette staging)

Branche : `task/r-suspension`, depuis `integration/v2` (91cc921). Worktree `C:\projets\hf-r`. Pas de push, pas de fusion. Aucune action sur staging ou production. Aucune migration.

## Décisions (29/11/2026)

| Décision | Raison | Alternative écartée |
|---|---|---|
| API publique et sitemap des ventes : filtre `owner__is_active=True` ; détail d'une vente masquée en 404 | Seule la suspension doit changer le résultat | `marche_shop_q` : avec `MARKET_REQUIRE_VERIFIED`, il masquerait aussi des boutiques non vérifiées hors du Marché |
| Ouverture : contrôle dans `enforce_opening_rules` (bouton vendeur, Celery, bandeau de la fiche vente), message propre à l'ouverture | Point de passage déjà commun ; la vente reste « programmée » et s'ouvre après réactivation si le créneau le permet | Contrôle dans la vue seule : Celery passerait |
| Admin des ventes : refus du passage forcé à « en direct » | C'est aussi une ouverture, qui ne passe pas par `enforce_opening_rules` | Laisser ce chemin ouvert |
| `/f/<slug>/pulse/` : 404, contrôlé avant le cache | Aucun chiffre de la vente ne sort ; même réponse que le détail de l'API | Réponse 200 « terminée » : état inventé |
| « M'alerter » : 404 avec `{"error": "Boutique indisponible pour le moment."}`, rien n'est enregistré | Le script existant affiche déjà ce champ `error` | 200 silencieux : la cliente croirait être inscrite |
| **Point 3 : lecture seule** de « Is active » (fiche boutique et bloc de la fiche utilisateur), avec une aide qui renvoie aux actions | **C'est la solution la plus simple et la moins risquée : elle ferme le contournement sans ajouter de second chemin d'écriture, et le motif reste obligatoire.** | Journaliser la case cochée sans motif : deux chemins à maintenir et des entrées sans motif |

« Is active » de l'**utilisateur** (connexion) reste modifiable : ce n'est pas l'état de la boutique.

## Fait
Un commit par point :
- `a36b611` : API publique et sitemap des ventes. Tests : `flash_sales/tests_suspension_public.py` (4).
- `651f621` : ouverture, pouls, « M'alerter ». Tests : `flash_sales/tests_suspension_opening.py` (5), `analytics/tests_boutique_suspendue.py` (+3).
- `0de10e0` : admin. Tests : `accounts/tests_suspension_admin.py` (5).

## Vérifications (Windows, `.venv` du dépôt principal)
- Suite complète `pytest --ds=config.settings.test`, sans `DISTRIB_ENABLED`, apps concernées comprises : 2449 réussis, 7 ignorés, 1 xfail, 0 échec (1021 s).
- `ruff check . --select E,F,W --ignore E501` (ruff 0.16.9) : « All checks passed! ».
- `pip check` : « No broken requirements found. »
- `manage.py check` : aucun problème ; `makemigrations --check --dry-run` : aucun changement.

## Décision à trancher (comportement non modifié)
**Accès de la vendeuse suspendue à ses commandes.** `/orders/dashboard/` et `/orders/seller/deliveries/` la renvoient vers `/seller/`, sans bandeau de suspension ; les fragments et actions protégés par le même contrôle répondent 403 « Profil vendeur requis. ». Elle ne peut donc plus y traiter les commandes déjà prises. La page de confirmation de l'admin dit pourtant que « les ventes et commandes existantes restent consultables ». À décider : garder le blocage, ouvrir en lecture seule, ou permettre de terminer les livraisons en cours ; puis aligner ce texte.

## Non fait / risques
- Vérification sur SQLite seulement : la suite PostgreSQL (`config.settings.test_pg`) de la CI n'a pas été lancée. Aucun essai dans un navigateur, staging non redéployé.
- Une page `/f/` ouverte avant la suspension ne se recharge pas : le pouls répond 404, le script (non modifié) espace ses appels et les derniers chiffres restent affichés. Les nouvelles commandes sont refusées.
- La suspension ne change pas le statut enregistré d'une vente.
- Hors périmètre, constaté à la lecture du code et non modifié :
  - `send_pending_sale_reminders` ne filtre pas les boutiques suspendues (sans effet tant que les SMS sont désactivés) ;
  - la page `/order/` reste consultable, avec la commande refusée.
- Registre des findings non modifié.

## Validation par le fondateur

```bash
pytest --ds=config.settings.test flash_sales/tests_suspension_public.py flash_sales/tests_suspension_opening.py analytics/tests_boutique_suspendue.py accounts/tests_suspension.py accounts/tests_suspension_admin.py
```

Après un redéploiement sur staging (action du mainteneur), sur une boutique de test : la suspendre par l'action, puis vérifier que ses ventes sont absentes de `/api/v1/flash-sales/` et de `/sitemap.xml`, que l'ouverture d'une vente programmée est refusée et que « Is active » n'est plus modifiable sur les deux fiches. La réactiver par l'action.
