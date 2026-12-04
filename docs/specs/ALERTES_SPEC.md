# Spec : alertes d'inscription et prise en charge des nouvelles boutiques

Brief : `docs/specs/ALERTES_BRIEF.md`. Branche `task/d-alertes-inscription` (base `origin/main` 25ce9c6).
Validée par le fondateur le 04/12/2026 (7 choix + précisions).

## Intention

Être averti quand une vraie vendeuse s'inscrit, la prendre en charge, et savoir d'où elle vient.

## Approches considérées

1. **Champs sur `SellerProfile` + service `accounts/services/signup.py` (retenue)** : origine et prise en
   charge portées par la boutique ; l'inscription, l'admin et le pilotage lisent le même service.
2. Modèle séparé `SignupLead` : historique plus riche, mais table, jointures et reprise en plus pour deux champs.
3. Tout déduire à la lecture (`Referral`, invitations, journal) : sans migration, mais incapable de
   distinguer `direct` de `team`, et la valeur changerait après coup.

## Décisions

### Origine (`SellerProfile.signup_origin`)

Valeurs : `direct`, `partner_link`, `partner_code`, `reseller_invite`, `team`, `unknown`.
Défaut `unknown`, aussi en base (`db_default`) : un retour arrière du code sans retour des migrations
ne doit pas casser les inscriptions.

| Chemin de création | Origine |
|---|---|
| `register_view`, parrainage de source `code` | `partner_code` |
| `register_view`, parrainage de source `link` | `partner_link` |
| `register_view`, sinon invitation grossiste en attente sur ce numéro (Distrib activé, grossiste actif) | `reseller_invite` |
| `register_view`, sinon (ou si la recherche d'invitation échoue) | `direct` |
| `register_user` (API retirée, non branchée) | `direct` |
| Admin Django : ajout d'une boutique, ou boutique ajoutée depuis la fiche utilisateur | `team` |
| `seed_marche_demo`, `seed_demo_distrib`, `seed_partners_demo` | `team` |

La saisie assistée ne crée aucune boutique. L'origine et `handled_at` sont en lecture seule dans l'admin.

Reprise des boutiques existantes (migration de données séparée) : `unknown`, sauf celles dotées d'un
`Referral` de source `link` (`partner_link`) ou `code` (`partner_code`). Source `manual` : `unknown`.

### Journal d'audit

`register_view`, dans la transaction du compte, sous point de sauvegarde et `try/except` :
`seller.registered`, entité `SellerProfile`, acteur = le nouveau compte ; métadonnées `seller_code`,
`business_name`, `origin`, `partner_id` (seulement s'il y a un partenaire). Ni téléphone ni mot de passe.

### Prise en charge

`SellerProfile.handled_at` (nul par défaut). Action d'admin « Marquer comme prise en charge »
(permission de modification) : renseigne la date des boutiques non encore traitées et écrit
`seller.handled`. Un second passage ne change rien. Filtre d'admin « À prendre en charge ».

« À prendre en charge » = origine `direct`, `partner_link`, `partner_code` ou `reseller_invite` et
`handled_at` vide, **sans limite d'ancienneté**.

### Pilotage

- `/platform-admin/` : tuile « Nouvelles inscriptions (7 jours) » : total et répartition sur 7 jours
  glissants (mêmes quatre origines, `team` et `unknown` exclus) + nombre à prendre en charge, avec un
  lien vers la liste d'admin filtrée.
- `/platform-admin/boutiques/` : colonne « Origine », filtre `?origine=` (valeur inconnue ignorée),
  conservé avec `?ordre=recent` et `?q=`. Le rang reste le rang d'inscription global.

### Alerte e-mail

- `TEAM_ALERT_EMAILS` : liste séparée par des virgules, vide par défaut (désactivé).
- `HAYAFLASH_PUBLIC_BASE_URL` : ajouté aux réglages de base, vide par défaut ; s'il est renseigné il
  prime, sinon l'URL de la requête d'inscription (`analytics.services.share_links.absolute_url`).
- Après le commit : tâche Celery `accounts.notify_team_new_signup(seller_id, shop_url)`. Un e-mail
  par inscription, adressé à la liste. Sujet « Nouvelle inscription HayaFlash : <nom commercial> ».
  Corps : nom commercial, code boutique, origine, partenaire s'il y en a un, date, lien vers
  `/platform-admin/boutiques/<id>/bilan/`. Aucun téléphone ni mot de passe. Les retours à la ligne du
  nom commercial sont aplatis.
- Ni la mise en file (Redis arrêté) ni l'envoi (SMTP) ne cassent l'inscription ; l'échec est journalisé
  avec le type d'erreur et l'identifiant de boutique seulement. Pas de nouvel essai automatique.

### Essai échu

`alerts()["trial_expired"]` : partenaires de phase essai, statut actif, `trial_end` < aujourd'hui.
Compté dans `total`, affiché dans le panneau Alertes avec « Ouvrir la fiche ».

## Hors périmètre

Voir brief § 5. Aucun texte visible par la vendeuse ne change. Le fichier compose n'est pas modifié ;
`TEAM_ALERT_EMAILS` se renseigne dans le `.env` du serveur. Aucune donnée de production modifiée à la main.

## Critères d'acceptation

A1 à A12 du brief.
