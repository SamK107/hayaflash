# Preuves de la mise à jour de gouvernance du 03/12/2026

Base : `origin/main` = `25ce9c6`. Branche : `task/gouvernance-maj`. Documents seuls : aucun code modifié, aucun accès au
serveur. Les sorties du VPS ci-dessous ont été collées par le mainteneur ; les relevés du PC et de GitHub ont été faits
en lecture seule par l'assistant.

## 1. Déploiement de la phase C en production (sorties collées par le mainteneur)

- `deploy_vps.sh /srv/hayaflash-prod --ref origin/main` : isolation OK ; sauvegarde
  `/srv/backups/hayaflash-prod/2026-12-03_2020` (« `offsite=locale-seulement` », `BACKUP_REMOTE` vide) ;
  `087129c` (#112) vers `25ce9c6` (#113) ; `Applying flash_sales.0016_flashsale_closed_at... OK` ; `nginx -t` OK puis
  « signal process started » ; « Déploiement terminé ».
- Après : `/health/` 200 par `127.0.0.1:8021` ; `web` et `worker` `healthy`, `beat` `Up` (sonde désactivée), `db` et
  `redis` `healthy`, `nginx` `Up 3 days` ; dépôt à `25ce9c6` ; aucune ligne `broker_connection_retry` dans les 60
  dernières lignes du worker.
- Ces sorties datent d'environ une minute après le redémarrage : elles ne prouvent pas la stabilité du worker.

## 2. CI (`gh run view`, journaux lus le 03/12/2026)

| Run | Branche / SHA | Tests | Couverture | Durée des tests |
|---|---|---|---|---|
| 47093021389 (CI) | `integration/phase-c` `0f228e7` | 2 576 réussis, 2 ignorés, 1 xfail | 36 036 / 974 (97 %) ; critiques 2 987 / 233 (92 %) | 8 min 59 |
| 47183376174 (Deploy : tests et image) | `main` `25ce9c6` | 2 576 réussis, 2 ignorés, 1 xfail | 36 036 instructions (97 %) | 8 min 28 |
| 47183376307 (CI) | `main` `25ce9c6` | 2 576 réussis, 2 ignorés, 1 xfail | 36 036 / 973 (97,30 %) ; critiques 2 987 / 233 (92 %) | 12 min 51 |

Aucune mention de Node 20 dans ces trois journaux ; « Build & push image » réussi ; « Deploy → Staging » et
« Deploy → Production » ignorés (`if: false`).

## 3. Copies des sauvegardes sur le PC (`D:\BACKUP_HAYAFLASH`, signatures de fichiers lues le 03/12/2026)

| Dossier | Fichiers | Date de copie | Contenu des 5 premiers octets |
|---|---|---|---|
| `prod\2026-11-30_0726` | `db.dump`, `media.tar.gz` | 01/12 07:29 | `pg_dump` en clair, gzip en clair |
| `prod\2026-12-02_2332` | `db.dump`, `media.tar.gz` | 03/12 11:17 | `pg_dump` en clair, gzip en clair |
| `prod\quotidien` | `db_2026-12-03_0245.dump`, `media_2026-12-03_0245.tar.gz` | 03/12 11:40 | `pg_dump` en clair, gzip en clair |
| `staging\2026-11-29_2102` | `db.dump`, `media.tar.gz` | 29/11 21:25 | `pg_dump` en clair, gzip en clair |

Aucun fichier `.age`. Dans le planificateur de tâches du PC, aucune tâche dont le nom contient « haya » ; la tâche
« Symain - Sync backups offsite » existe, son script ne mentionne pas « hayaflash ». Le contenu des sauvegardes n'a pas
été ouvert. L'état du chiffrement du disque D: lui-même (BitLocker) n'a pas été contrôlé.

## 4. Constats rejoués dans le code de `25ce9c6`

- F-62 : `subscriptions/billing_views.py:264-266`, un statut non `SUCCESS` passe un paiement `PENDING` à `FAILED`.
- F-97 : `templates/flash_sales/analytics_dashboard.html:26-27` affiche `kpis.total_orders` sous « Commandes livrées » ;
  `orders/services/dashboard.py:103` le définit comme toutes les commandes non annulées.
- F-71 : aucune occurrence de `max_orders` dans `orders/`.
- F-168 : aucune occurrence de « grossiste » dans `templates/core/legal/`.

## 5. Limites

La matrice de traçabilité (phase 1) et les constats ⬜ non cités ci-dessus n'ont pas été réaudités. Staging, Sentry,
HestiaCP, e-mail et DNS n'ont pas été contrôlés.
