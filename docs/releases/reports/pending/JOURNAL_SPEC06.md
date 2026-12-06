# Journal — SPEC_06 phase 1 (branche task/spec06-confirmation)

Date : 06/12/2026. Audits : `AUDIT_SPEC06.md`. Plan : `docs/specs/SPEC06_PLAN.md`.

## Décisions prises pendant l'implémentation

| Sujet | Décision | Pourquoi |
|---|---|---|
| Numéros fictifs (F2.3, D5) | Activés : plage `+223 01 00 00 00` à `+223 01 00 99 99` | A1 concluant ; plage acceptée par les validateurs existants et par le formulaire du grossiste |
| Colonnes non nulles | `db_default` en plus de `default` | L'image précédente peut encore écrire après la migration (retour arrière) |
| Numéro de paiement figé (D3) | Calculé à chaque nouvelle commande, même drapeau faux | Invisible ; disponible dès l'activation. La page `/c/` lit seulement le numéro figé |
| Commande mêlant produit du grossiste et autre produit | Aucun numéro affiché | Garde-fou : jamais de mauvais numéro, jamais de repli sur la revendeuse |
| Confirmation après échéance | Acceptée tant que la commande est ouverte | D4 : rien n'est annulé par défaut ; une réponse tardive évite un appel |
| Après « Oui, je confirme » | État figé, plus d'annulation sur la page | SPEC_06 F1.3 « état figé » |
| Message de demande | Nouveau `build_confirmation_request_message` (accentué), mêmes lignes d'articles et même `build_whatsapp_share_url` | L'ancien message annonce « Commande confirmee » avant la réponse ; il reste inchangé |
| Interface du numéro de paiement (F3.3) | Visible seulement avec `CLIENT_CONFIRMATION_ENABLED` | Drapeau faux : aucun changement visible ; sinon le texte « affiché à tes clientes » serait faux |
| Éléments admin (F2, F3.4) | Visibles sans drapeau | Réservés à l'équipe |
| Boutique suspendue | Les actions `/c/` sont dans `WRITE_ALLOWED_VIEWS` (action cliente) ; la vendeuse suspendue connectée ne peut pas agir sur sa propre boutique ; pas d'annulation automatique pour elle | Lecture seule non contournable par le lien |
| `accounts/tests_suspension_readonly.py` | Deux entrées ajoutées au dictionnaire d'arguments du test de la liste d'exemptions | Nécessaire pour inverser les nouvelles routes ; aucune assertion modifiée |
| Annulation | Extraction de `cancel_open_order` dans `delivery/services/delivery.py` | Un seul chemin pour vendeuse, cliente et échéance (R-C2) |
| Jeton dans les journaux | `/c/<jeton>` masqué (Django, Gunicorn, Sentry, Nginx du conteneur) | Même risque que F-109 |
| Frais de livraison, variante, page de suivi | Absents | SPEC_04 non implémentée (A3) ; non réimplémentée |

## Laissé de côté (point réservé)

F3.2 « sous le bouton Commander » pour les boutiques indépendantes : contredit `analytics/tests_paiement_om.py` et publierait le numéro de connexion des boutiques existantes. À trancher par le mainteneur. Le service `accounts/services/payment_number.py` est prêt.

## À faire à la main

- Nginx de l'hôte : reporter les deux lignes `/c/` de `infra/nginx/hestia_masque_jeton.conf` (après validation).
- Admin : le réglage du délai se crée dans « Réglage de la confirmation cliente » (absent = 120 minutes).

## Vérification (06/12/2026)

- Tests voisins (`orders accounts analytics distrib core delivery flash_sales notifications subscriptions assist`, `-n 4`) : 1 échec, 1914 réussis, 6 ignorés, 1 xfail, 591 sous-tests réussis (844 s).
- L'échec : `core/tests_smoke_script.py::test_all_2xx_passes` (« pattern 'HayaFlash' absent » sur le manifest). Relancé seul trois fois : 8 réussis à chaque fois. Cause probable, non démontrée : `infra/scripts/smoke_test.sh` écrit dans un fichier fixe `/tmp/hf_smoke_body`, partagé entre exécutions parallèles. Script et test non touchés par la branche ; non corrigé.
- Suite complète non lancée (à la charge du coordinateur).
- TDD : échec avant implémentation constaté pour les tâches 1 et 2 ; pour les tâches 3 à 5, tests écrits avant le code sans exécution en échec enregistrée.
