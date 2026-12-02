# Journal — Tâche B : premier lien gagnant (lien personnel `/r/<code>/`)

Branche : `task/b-lien-premier-gagnant` (worktree `C:\projets\hf-b`). Base : `0d2b9e1`.

## 2026-11-21 — Décisions

| Décision | Raison | Alternative écartée |
|---|---|---|
| Un cookie `hf_ref` déjà valide (partenaire éligible, `find_partner_for_new_referral`) n'est pas réécrit. Un cookie désignant un partenaire devenu inéligible est remplacé. | Brief §6.2 : première attribution gagnante ; `EXECUTION_V2.md` décide la même règle. Réutilise la règle d'éligibilité existante, pas de nouvelle logique. | Ne rien toucher et documenter : écarté, la recette C2 du brief échoue sinon. |
| Le clic reste enregistré (`PartnerClick`) même si le cookie n'est pas réécrit. | Un clic n'est pas une attribution ; les statistiques de clics restent justes. | Ne pas compter le second clic : perte d'information sans bénéfice. |
| La durée de vie du cookie d'origine est conservée (pas de prolongation au second clic). | « Garde la durée de vie actuelle » ; le cookie n'est pas réécrit, donc son `max-age` d'origine s'applique. | Prolonger à chaque clic : changerait la fenêtre de 30 jours du brief. |
| Test existant `test_rate_limit_per_ip_stops_recording_but_answers_the_same` adapté : ajout de `self.client.cookies.clear()` avant la requête de l'« autre visiteuse ». | Le client de test conservait le cookie posé par les trois premiers clics ; le test vérifiait « une autre IP reçoit son cookie », ce qui reste vrai pour un navigateur vierge. Assertion inchangée. | Affaiblir l'assertion : écarté. |

## 2026-11-21 — Fichiers

- `partners/views.py` : garde avant `set_cookie` ; docstring mise à jour.
- `partners/tests_premier_lien.py` (nouveau) : 7 tests (premier lien gagnant, deuxième clic sur le même lien, cookie absent, cookie expiré supprimé par le navigateur, cookie d'un partenaire inéligible remplacé, lien invalide avec cookie valide sans blocage de l'inscription, lien invalide sans cookie sans blocage).
- `partners/tests_attribution.py` : une ligne ajoutée (vidage des cookies) dans un test existant, voir ci-dessus.

## Vérifications

- `pytest --ds=config.settings.test partners` : 591 passed (avant l'ajout du test de cohérence final).
- `makemigrations --check` : « No changes detected ».
- `ruff check` sur `partners/views.py` et `partners/tests_premier_lien.py` : OK.
- `ruff format --check` : OK sur les deux fichiers.
- Erreurs ruff déjà présentes dans `partners/tests_attribution.py` (non introduites ici, non corrigées car hors périmètre) : `B017` ligne ~305 (`assertRaises(Exception)`), et un avertissement de format ligne ~60.

## Incertitudes notées

- Le cookie est vérifié par `find_partner_for_new_referral`, qui exige `accepts_new_referrals` : un partenaire en phase « essai » est donc considéré éligible seulement pendant son essai. C'est le comportement existant, inchangé.
- Le navigateur qui n'envoie pas de cookie (refus des cookies) retombe sur le comportement d'un cookie absent : pas de régression, mais pas de premier lien garanti non plus.

## Non fait / hors périmètre

- Correction des deux erreurs ruff préexistantes dans `tests_attribution.py` (hors périmètre de la tâche).
- Aucun changement de la règle d'attribution à l'inscription (`attribute_registration`) : elle lit toujours le cookie tel qu'il est.

## Commandes de validation pour le fondateur

```
cd C:\projets\hf-b
C:\projets\hayaflash\.venv\Scripts\python.exe -m pytest --ds=config.settings.test partners -q
C:\projets\hayaflash\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings.test
```

---

# Journal — Phase B : socle commercial (01/12/2026)

Section ajoutée : ce fichier contenait déjà l'ancienne tâche B (ci-dessus), conservée telle quelle.
Branche : `task/b-socle-commercial` (worktree `C:\projets\hf-phase-b`). Spec : `docs/specs/B_SPEC.md`. Plan : `docs/specs/B_PLAN.md`.
Exécution en ligne, TDD, sans sous-agents (revue finale faite par l'auteur).

## Décisions du fondateur (feu vert)

Migration `subscriptions/0012` (RunPython) accordée ; F12 sans écran ; refus par défaut des écritures avec exemptions
(connexion, déconnexion, mot de passe, actions clientes, webhooks Orange, demandes sur les données personnelles) ;
Distrib non bloqué ; achat d'abonnement bloqué ; expiration 48 h suspendue.

## Décisions prises pendant l'exécution

| Décision | Raison | Alternative écartée | Coût si faux |
|---|---|---|---|
| Expiration : à la réactivation, 48 h repartent de l'entrée `shop.reactivated`. | Sans cela, les commandes anciennes seraient annulées à l'exécution suivante. | Simple filtre sur `is_active` : annulation immédiate à la réactivation. | Stock réservé 48 h de plus. |
| Données personnelles : aucune vue à exempter (demandes par e-mail, adresse dans le bandeau). | Aucune vue de ce type dans le code. | Créer une vue : hors périmètre. | Une vue ajoutée plus tard serait bloquée tant qu'elle n'est pas listée. |
| `payments-webhook` et `partner_doc_accept` non exemptés. | Absents de la liste du feu vert ; le premier est un appel serveur sans session. | Les exempter d'office. | Une suspendue connectée ne peut pas accepter un document partenaire (Q10). |
| Comptes `is_staff` jamais filtrés. | Équipe, pas vendeuse. | Filtrer aussi le staff. | Un compte staff à boutique suspendue garde l'écriture. |
| `config/settings/test.py` : middleware et context processor ajoutés à sa liste propre, plus un test sur `base.py`. | Constaté au premier test : les réglages de test dupliquent ces listes. | — | — |
| `flash_sales/tests_suspension_opening.py::test_seller_open_view_is_refused` : le middleware est retiré pour ce seul test. | Il vérifie la seconde barrière (vue). Assertions inchangées ; le refus HTTP est couvert par le nouveau test. | Remplacer l'assertion : affaiblirait la couverture de la vue. | — |
| `flash_sales/tests_marche_vitrine.py` : deux URL attendues passent à `/?s=marche#p-…` (toujours exactes). | Marquage F12 prévu au plan. | — | — |
| `subscriptions/tests_plans.py::test_data_migration_seeds_three_rows` : quatre lignes attendues, BUSINESS inactive ; assertions FREE/MEDIUM/PRO inchangées. Nom du test conservé. | Migration 0012 accordée. | Ne pas créer la ligne : erreurs journalisées à chaque lecture. | Nom de test devenu inexact. |
| Mes propres tests corrigés : la page « Livraisons » complète ne contient pas les lignes (fragment HTMX) ; pas d'ancre produit dans le jeu de données de `test_market_links`. | Attentes fausses du plan. | — | — |
| `PLAN_FEATURES` inchangée ; BUSINESS hérite de PRO via `PLAN_INHERITS`. | `tests_plan_features.py` passe sans modification. | Ajouter BUSINESS à la matrice. | — |
| JavaScript F12 vérifié en exécutant les deux fonctions dans Node (fetch simulé, 8 cas). | La prévisualisation exigeait de modifier le dossier principal. | Modifier `.claude/launch.json` hors worktree. | Comportement en navigateur réel non vu. |
| Tests ciblés aussi lancés sur le PostgreSQL local `hf-pg-test` (129 réussis). | La requête d'expiration combine verrou et exclusions sur relations facultatives. | S'en tenir à SQLite. | — |

## Points mineurs relevés à la revue, non corrigés

- Les autres pages vendeur d'une suspendue (détail de vente, produits, profil, abonnement) affichent encore des boutons ; le clic répond 403.
- Le sous-titre de la page Commandes dit toujours « Confirme ou annule ici » en lecture seule.
- Le middleware ne couvre pas les effets d'écriture sur un `GET` : `payment_cancel_view` peut encore passer un paiement en attente à « annulé ».
- La page « inscrites » reste consultable avec ses liens WhatsApp manuels (le marquage « contactée » est refusé).

## Questions ouvertes

Q1 à Q10 : `docs/specs/B_SPEC.md` § 10.

## Rapport final

| Critère | Test | Résultat |
|---|---|---|
| A1 | `accounts/tests_suspension_readonly.py` (un sous-test par écriture, base inchangée ; consultation par route) ; `orders/tests_expiration_suspension.py` | Vert |
| A2 | `accounts/tests_suspension_banner.py::SuspensionAdminTextTests` | Vert |
| A3 | `subscriptions/tests_business_locked.py` ; `tests_plan_features.py` inchangé | Vert |
| A4 | `grep -n APDP docs/releases/PREREQUIS_PROD.md` (section 8) | Présente |
| A5 | `analytics/tests_sale_source.py` (F12, collecte) ; liste d'attente, bilan, ligne de valeur, boutique personnalisée, F12 lecture : Q1 à Q5 | Vert / en questions ouvertes |
| A6 | ruff 0.16.9 (commande CI) ; `check` ; `makemigrations --check` ; suite complète SQLite | « All checks passed! » ; aucun problème ; aucun changement ; 2506 réussis, 7 ignorés (concurrence PostgreSQL), 1 xfail, 0 échec ; couverture globale 96,58 % (seuil 60), modules critiques 92 % (seuil 88) |

Couverture : pas de mesure de référence prise avant les changements ; la non-baisse est prouvée par les seuils de la CI seulement.
PostgreSQL local (`hf-pg-test`) : 129 tests ciblés réussis (expiration dont concurrence, suspension, F12, BUSINESS, migration 0012).
La suite complète sur PostgreSQL n'a pas été lancée.

Migrations : `subscriptions/0011_plan_business_choices` (choix seuls), `subscriptions/0012_seed_plan_business` (RunPython, une ligne, réversible), `analytics/0003_ordersource` (CreateModel).

Non vérifié : navigateur réel, suite complète PostgreSQL, staging, version en production.

Validation par le fondateur :

```
cd C:\projets\hf-phase-b
C:\projets\hayaflash\.venv\Scripts\python.exe -m pytest --ds=config.settings.test accounts orders/tests_expiration_suspension.py subscriptions/tests_business_locked.py analytics/tests_sale_source.py -q
```

## Ajustements finaux (01/12/2026)

Décisions du fondateur : Q7 gardée telle quelle ; Q9 : l'import de produit Distrib est bloqué pour une boutique suspendue, la réponse à un versement reste permise ; Q10 : acceptation d'un document partenaire exemptée ; Q8 reportée en phase C (rien fait).

| Décision | Raison | Coût si faux |
|---|---|---|
| `WRITE_BLOCKED_VIEWS = {"distrib:reseller_import"}`, testé avant l'exemption de l'espace `distrib:`. | Seule vue Distrib qui crée un produit dans la boutique de la revendeuse (`distrib/views_stock.py`). | Une autre action Distrib qui écrit dans la boutique resterait permise. |
| `partner_doc_accept` ajoutée aux exemptions (elle ne l'était pas). | Décision Q10. | — |
| Contrôle des réglages par test : seuls `base.py` et `test.py` définissent `MIDDLEWARE` ; `prod`, `staging`, `dev` héritent de `base`, `test_pg` de `test`. | Demande 2a. | Un futur fichier qui redéfinit `MIDDLEWARE` fera échouer le test. |
| Authentification de l'API : session seule (`SessionAuthentication`), aucune application jeton ou JWT ; aucun contournement du middleware. Testé. | Demande 2b. | — |
| Message de suspension : déjà correct en UTF-8, test ajouté. | Demande 3. | — |

Réponse à la question 4 (Q7), sans rien construire : voir le rapport de la session. Tests : `accounts/tests_suspension_exemptions.py`.

