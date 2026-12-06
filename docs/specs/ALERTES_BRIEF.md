# Brief : alertes d'inscription et prise en charge des nouvelles boutiques

Branche : `task/d-alertes-inscription`, créée depuis `origin/main` (25ce9c6, phase C en production).
Worktree : `C:\projets\hf-alertes`. Méthode : Spec-Driven Development avec Superpowers.

## 1. Contexte et besoin

Constat lu dans le code (à confirmer, voir section 3) :

- `core/views.py::register_view` crée un `User` et un `SellerProfile` actifs, connecte la vendeuse, puis appelle `partner_attribution.attribute_registration`. Aucune ligne de journal d'audit, aucune notification à l'équipe.
- Rien ne distingue une boutique inscrite seule d'une boutique créée par l'équipe, par saisie assistée ou pour un test.
- `partners/services/reporting.py::alerts()` ne couvre que quatre cas (partenaire inactif depuis 60 jours, inscription signalée, place libérable, versement en retard). Un partenaire en phase essai dont `trial_end` est passé reste « actif » sans aucune alerte.

Besoin du fondateur : être averti quand une vraie vendeuse s'inscrit, la prendre en charge, et voir d'où elle vient (directe, lien partenaire, code, invitation grossiste, créée par l'équipe).

## 2. Règles à respecter

- Aucun push, aucun merge vers main, aucun déploiement depuis cette tâche. Le fondateur fusionne dans une branche d'intégration après relecture.
- Aucune modification des données de production (partenaires, prospects, boutiques).
- Aucun contrôle de la CI abaissé. Lint avec la commande exacte de la CI : `ruff check . --select E,F,W --ignore E501`. Tests : `pytest --ds=config.settings.test`. Le CI tourne sous PostgreSQL.
- Couverture inchangée : seuil global 60, modules critiques (orders, payments, products, flash_sales) 88.
- PowerShell 5.1 : pas de `&&`.
- Ne pas modifier les CGU ni les documents du programme partenaire.
- Faible consommation de jetons : pas de fan-out inutile. Prévenir avant toute étape gourmande.
- Rapport final en français, avec le diff des fichiers touchés et les résultats des commandes.

## 3. À vérifier d'abord, sans coder

Rapporter en 10 lignes maximum avant de coder si un constat diffère de ce brief.

- Tous les endroits qui créent un `SellerProfile` : inscription publique, admin Django, saisie assistée (`assist`), invitations de revendeurs Distrib, seeds, commandes de gestion.
- L'aide d'audit (`core.models.audit`) et les actions déjà journalisées.
- Les réglages e-mail existants (`EMAIL_*`, `DEFAULT_FROM_EMAIL`) et la présence de Celery pour l'envoi asynchrone.
- La source des chiffres de `platform_admin_dashboard` et de `analytics.services.monthly_report.list_shops`.
- Le réglage d'URL de base existant pour construire un lien absolu vers la fiche d'une boutique.

## 4. Périmètre

**P1. Journal d'audit à l'inscription.** Dans `register_view`, dans la même transaction que la création du compte, écrire une ligne `seller.registered` avec : code boutique (`seller_code`), nom commercial, origine, identifiant du partenaire s'il y en a un. Jamais le numéro de téléphone, jamais le mot de passe. Un échec d'écriture ne doit jamais faire échouer l'inscription.

**P2. Origine de la boutique.** Nouveau champ `signup_origin` sur `SellerProfile`, avec les valeurs : `direct`, `partner_link`, `partner_code`, `reseller_invite`, `team`, `unknown`. Chaque chemin de création trouvé en section 3 renseigne la bonne valeur. Migration additive et réversible. Les boutiques existantes passent à `unknown`, sauf celles qui ont déjà un `Referral` : pour elles, dériver `partner_link` ou `partner_code` depuis la source du `Referral`. Ne rien deviner d'autre.

**P3. Prise en charge.** Champ nullable `handled_at` sur `SellerProfile`. Action dans l'admin Django « Marquer comme prise en charge » qui renseigne `handled_at` et écrit une ligne d'audit `seller.handled`.

**P4. Pilotage plateforme.**
- Admin Plateforme (`/platform-admin/`) : tuile « Nouvelles inscriptions (7 jours) » avec le total, la répartition par origine, et le nombre « à prendre en charge » (inscriptions `direct`, `partner_link`, `partner_code` ou `reseller_invite` avec `handled_at` vide). Exclure `team` et `unknown`.
- `/platform-admin/boutiques/` : colonne « Origine », filtre `?origine=`, conserver `?ordre=recent`, rester réservé au personnel.

**P5. Alerte e-mail à l'équipe.** Nouveau réglage `TEAM_ALERT_EMAILS` (liste séparée par des virgules, vide = désactivé, vide par défaut). À chaque inscription publique, une tâche Celery lancée après le commit (`transaction.on_commit`) envoie un e-mail : sujet « Nouvelle inscription HayaFlash : <nom commercial> » ; corps avec nom commercial, code boutique, origine, nom du partenaire s'il y en a un, date, lien absolu vers la fiche de la boutique (`/platform-admin/boutiques/<id>/bilan/`). Pas de téléphone, pas de mot de passe. Un seul e-mail par inscription. Un échec d'envoi est journalisé sans donnée personnelle et ne casse jamais l'inscription.

**P6. Alerte « essai échu ».** Dans `partners/services/reporting.py::alerts()`, ajouter la clé `trial_expired` : partenaire en phase essai, statut actif, dont `trial_end` est antérieur à aujourd'hui. Compter dans `total`, afficher dans le panneau Alertes de `partners/dashboard.html` avec « Ouvrir la fiche ». Aucune alerte pour un partenaire en phase contrat.

**P7. Documentation.** Variable d'environnement `TEAM_ALERT_EMAILS` dans `.env.example` et le runbook. Courte procédure « chaque matin » pour le fondateur (où regarder, comment marquer une inscription prise en charge). Inscrire au registre des findings le manque d'alerte d'inscription (numéro suivant du registre) et son traitement.

## 5. Hors périmètre

- Envoi WhatsApp automatique, résumé quotidien par e-mail.
- Commission des partenaires sur les grossistes, vue consolidée directs/affiliés/grossistes.
- Modification des textes, validations ou limites de l'inscription visibles par la vendeuse.
- Toute écriture sur les données de production (le cas d'Ibrahim et des prospects est une décision du fondateur).

## 6. Critères d'acceptation

- **A1** Une inscription publique réussie crée exactement une ligne `seller.registered` avec l'origine, sans téléphone ni mot de passe.
- **A2** Si l'écriture d'audit ou l'alerte e-mail lève une exception, l'inscription réussit quand même (test dédié).
- **A3** Chaque chemin de création de boutique renseigne l'origine correcte, avec un test par chemin.
- **A4** Migration additive et réversible ; boutiques existantes à `unknown`, sauf celles dotées d'un `Referral`.
- **A5** Liste des boutiques : colonne Origine, filtre `?origine=`, tri récent conservé, accès personnel seulement, tests.
- **A6** La tuile « Nouvelles inscriptions » donne des chiffres justes et exclut `team` et `unknown` (test).
- **A7** L'action « Marquer comme prise en charge » renseigne `handled_at`, écrit l'audit et fait baisser le compteur « à prendre en charge ».
- **A8** E-mail envoyé seulement si `TEAM_ALERT_EMAILS` est renseigné, après le commit, une fois par inscription, sans donnée personnelle dans le corps.
- **A9** `alerts()["trial_expired"]` liste les essais échus, est compté dans le total, est affiché avec « Ouvrir la fiche », et n'apparaît pas pour une phase contrat.
- **A10** Non-régression : les tests existants d'inscription, d'attribution partenaire, de limitation de débit et de honeypot restent verts, sans modification de leurs attentes.
- **A11** CI verte : ruff exact, bandit, pip-audit, gitleaks, `check --deploy`, couverture aux seuils inchangés, PostgreSQL.
- **A12** Documentation et registre à jour (P7).

## 7. Livraison

- Rapport final : fichiers touchés, commandes lancées avec leurs résultats, écarts éventuels avec ce brief.
- Proposer en fin de rapport la recette cliquable sur staging : inscription d'un compte de test, ligne d'audit, tuile, filtre d'origine, action « prise en charge », e-mail reçu (si `TEAM_ALERT_EMAILS` est renseigné sur staging), alerte « essai échu » avec un partenaire de test.
- Ne pas déployer. Le fondateur lance lui-même les commandes sur les serveurs.
