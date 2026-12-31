# Commande en 500 (staging, 30/12/2026)

## Cause

`build_referral_loop_context` mettait des objets `FlashSale` dans `other_sales`, renvoyé tel quel
par `POST /api/v1/orders/`. Dès que la boutique avait une autre vente en cours : `TypeError` au
rendu JSON, donc 500 **après** l'enregistrement de la commande. Preuve : journaux web et nginx du
staging (6 réponses 500 entre 17:31 et 17:34 UTC), puis reproduction en local.

## Description de la demande (`task/commande-500` → `integration/spec06-fil`)

**fix(commande) : plus de 500 à la commande, messages d'erreur exacts**

- `other_sales` : titre et lien seulement, ventes encore commandables seulement.
- Bloc « après commande » protégé : en cas d'échec, 201 et journal `order_referral_block_failed`.
- Limite DRF propre à l'API commandes : 120/min/IP (au lieu de 30 « anon » et 100 « user »).
  La limite applicative (120/min/IP), la limite par numéro (10 / 10 min) et Nginx restent.
- Un message par cas d'erreur ; vocal trop long refusé avec message ; identifiant de commande
  gardé quand le succès est illisible.
- Registre : F-263 à F-268.

Aucune migration, aucun réglage d'environnement, aucune dépendance.

Non vérifié : essai sur téléphone, comportement en charge.

## Correctif urgent de production (`task/hotfix-commande-prod`, depuis `25ce9c6`)

Contenu : erreur 500, garde-fou, limite 120/min, identifiant de commande réutilisé (les deux
commits F-247 repris) et gardé si le succès est illisible. Les nouveaux messages d'erreur et le
contrôle du vocal n'y sont pas. F-226 (adresse rendue sur un rejeu au seul numéro de la commande)
n'est pas dans la production actuelle et n'est pas ajouté. Aucune migration, aucun changement de
`.env`, de compose, de Dockerfile ni de dépendances.

### Déploiement (par le mainteneur, après accord et après push de la branche)

Vérifier d'abord la version en service (attendu : `25ce9c6`) :

```bash
git -C /srv/hayaflash-prod rev-parse --short HEAD
```

Récupérer la branche (la simulation ne le fait pas), puis simulation, puis déploiement :

```bash
git -C /srv/hayaflash-prod fetch origin
```

```bash
cd /srv/hayaflash-prod && bash infra/scripts/deploy_vps.sh /srv/hayaflash-prod --ref origin/task/hotfix-commande-prod --dry-run
```

```bash
cd /srv/hayaflash-prod && bash infra/scripts/deploy_vps.sh /srv/hayaflash-prod --ref origin/task/hotfix-commande-prod
```

### Retour arrière

Redéployer l'ancienne version avec le même script. Il reconstruit l'image et relance
`collectstatic` dans le bon ordre :

```bash
cd /srv/hayaflash-prod && bash infra/scripts/deploy_vps.sh /srv/hayaflash-prod --ref 25ce9c6
```

Ne pas utiliser seule la commande affichée à la fin du déploiement : elle ne régénère pas les
fichiers statiques (F-262). Aucune base à restaurer (pas de migration).
