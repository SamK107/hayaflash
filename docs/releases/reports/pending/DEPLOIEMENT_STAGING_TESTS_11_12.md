# Jour de déploiement sur le staging — tests 11 et 12

> ## ⚠️ À lire d'abord : mise à jour du 22/12/2026
>
> Les §§ 1 à 10 visaient `6980e9a` puis une fusion en fast-forward. La cible est
> désormais `try/fusion-dec` **fusionnée par pull request** dans
> `integration/spec06-fil`, en une seule fois (le § 10 est remplacé). Les
> commandes des §§ 1.2, 2 à 9 restent valables.
>
> **Avant de fusionner** : la CI de `try/fusion-dec` doit être verte (F-222, F-223,
> F-224 du suivi).
>
> **Pull request (depuis le PC, lancée par Alex)** :
> `gh pr create --repo SamK107/hayaflash --base integration/spec06-fil --head try/fusion-dec`,
> puis fusion par « Create a merge commit » sur GitHub.
>
> **Dry-run sur le VPS** (après `git -C /srv/hayaflash fetch origin`) :
> `--ref origin/integration/spec06-fil`. Attendu : actuel `c765300` (à confirmer),
> migrations `orders/0009`, `products/0012`, `products/0013`, `subscriptions/0013`,
> `studio/0001` à `0006` ; autres changements sensibles : `Dockerfile`, les deux
> `docker-compose`, `requirements.txt`, `requirements-studio.txt`,
> `config/settings/`, `infra/scripts/`, `.github/workflows/deploy.yml`.
>
> **`.env` du staging (à la main)** : `CLIENT_CONFIRMATION_ENABLED=true`.
> Laisser `STUDIO_ENABLED` absent (HayaStudio coupé au premier déploiement).
> Après déploiement : contrôle « `rembg` absent » du § 10.3.

> Rédigé le 11/12/2026. Cible : `integration/spec06-fil` au commit **`6980e9a`**
> (suite complète verte : 2830 réussis, 9 ignorés, 1 échec attendu ; ruff vert).
> Le staging est aujourd'hui à **`c765300`** (dernier déploiement connu).
> Rien de ce document ne s'exécute tout seul. Chaque commande du VPS est lancée
> par Alex, ou par Claude **seulement** après son accord pour cette commande précise.
> `services.symain.africa` et les autres sites du VPS ne sont touchés par aucune étape.

Les valeurs entre `< >` sont à remplacer : `<domaine>` = domaine du staging,
`<slug>` = adresse courte de la vente de test, `<pk>` = numéro de la vente de test.

---

## 0. Trois pièges à connaître avant de commencer

1. **`deploy_vps.sh` déploie `origin/main` par défaut.** `main` ne contient rien de la
   recette. Il faut **toujours** `--ref origin/integration/spec06-fil`, au dry-run comme
   au déploiement réel. Contrôle : la ligne `Cible` doit afficher `6980e9a`.
2. **`--dry-run` ne fait pas le `git fetch`** (il l'affiche seulement). Sans fetch fait à la
   main avant, le dry-run répond « reference introuvable » : la branche poussée n'est pas
   encore connue du clone du VPS. Le fetch ne change aucun fichier de travail.
3. **`pytest` n'est pas dans l'image du VPS** (le Dockerfile n'installe que
   `requirements.txt`). Le test 12 automatique tourne donc **sur ton PC**, avec un
   PostgreSQL jetable, pas sur le staging. Le test 12 « deux appareils » (§ 5) tourne,
   lui, sur le staging, donc sur PostgreSQL.

Raccourci pour toutes les commandes du VPS (à coller une fois dans la session SSH) :

```bash
HF="docker compose --project-directory /srv/hayaflash -f /srv/hayaflash/docker-compose.production.yml"
```

---

## 1. Avant le déploiement

### 1.1 Sur le PC : vérifier ce qu'on va pousser

```powershell
git -C C:\projets\hf-integration-spec06 rev-parse --short HEAD
git -C C:\projets\hf-integration-spec06 status --short
```

Attendu : `6980e9a`, et aucune ligne de statut. Si le commit est autre, arrêter : la
recette verte porte sur `6980e9a`.

### 1.2 Sur le VPS : sauvegarde de la base du staging

```bash
bash /srv/hayaflash/infra/scripts/backup.sh /srv/hayaflash --dry-run
bash /srv/hayaflash/infra/scripts/backup.sh /srv/hayaflash
ls -1t /srv/backups/hayaflash | head -3
```

Noter le nom du dossier créé (`AAAA-MM-JJ_HHMM`, heure UTC = heure de Bamako) : c'est
celui qu'on restaure en cas de retour arrière (§ 8). Vérifier les empreintes :

```bash
cd /srv/backups/hayaflash/<AAAA-MM-JJ_HHMM> && sha256sum -c SHA256SUMS
```

Attendu : trois `OK` (`db.dump`, `media.tar.gz`, `backup.info`). Pas de `OK` partout =
on ne déploie pas. (Facultatif mais recommandé : `restore_test.sh` sur ce dossier,
voir `docs/SAUVEGARDES.md` § 6 ; il démarre un PostgreSQL jetable sans toucher aucune pile.)

### 1.3 Push de la branche (par Alex, depuis son PC)

```powershell
git -C C:\projets\hf-integration-spec06 push origin integration/spec06-fil
```

Rien d'autre n'est poussé. `main` ne bouge pas.

### 1.4 Sur le VPS : fetch puis dry-run

```bash
git -C /srv/hayaflash fetch origin
bash /srv/hayaflash/infra/scripts/deploy_vps.sh /srv/hayaflash --ref origin/integration/spec06-fil --dry-run
```

Ce que le dry-run doit annoncer (calculé sur `c765300..6980e9a`) :

| Ligne | Valeur attendue |
|---|---|
| Actuel | `c765300` |
| Cible | `6980e9a (origin/integration/spec06-fil)` |
| Commits | **30** (29 commits + 1 fusion) |
| Changements sensibles | **un seul fichier** : `orders/migrations/0009_orderitem_advised_price_snapshot.py` |
| nginx | « configuration inchangée → nginx -t et reload » (aucun fichier `infra/`, compose, Dockerfile ni `requirements` ne change) |

`orders/0009` ajoute une colonne **vide autorisée** (prix conseillé figé sur la ligne de
commande). Elle ne modifie aucune donnée existante. L'ancien code tourne avec cette colonne
en plus, donc un retour à `c765300` d'image reste possible sans l'annuler.

**On s'arrête si** : la cible n'est pas `6980e9a` ; l'actuel n'est pas `c765300` (alors le
nombre de commits change, à comprendre avant) ; une autre migration, `.env.example`,
compose, Dockerfile, `requirements` ou `infra/` apparaît dans les changements sensibles.

### 1.5 Déploiement réel

```bash
bash /srv/hayaflash/infra/scripts/deploy_vps.sh /srv/hayaflash --ref origin/integration/spec06-fil
```

Le script refait une sauvegarde, tague l'image actuelle `hayaflash:previous`, construit,
lance `collectstatic`, redémarre `web worker beat`, applique `migrate`, recharge nginx,
puis interroge `/health/` (12 essais). **Copier la commande de retour arrière affichée à
l'étape 7/7** : elle contient le commit précédent exact.

---

## 2. Juste après le déploiement : tout tourne ?

```bash
$HF ps
curl -s -H "Host: <domaine>" -H "X-Forwarded-Proto: https" http://127.0.0.1:8020/health/
$HF exec -T web python manage.py showmigrations orders | tail -3
$HF exec -T nginx nginx -t
$HF logs --tail=40 worker beat
```

| Contrôle | Attendu |
|---|---|
| `ps` | `db`, `redis`, `web`, `worker`, `beat`, `nginx` tous « running » (`db`, `redis` « healthy ») |
| `/health/` | `"status":"ok"`, `"database":"ok"`, `"cache":"ok"`, `"celery":"ok"` |
| Cache | Le `cache: ok` est un aller-retour réel dans Redis : c'est la preuve. Ne pas taper le mot de passe Redis en ligne de commande. |
| Celery | `celery: ok` = le battement `core.celery_heartbeat` est récent (worker **et** beat). `stale` ou `missing` = l'un des deux ne tourne pas : lire les journaux. |
| Migration | `[X] 0009_orderitem_advised_price_snapshot` |
| nginx | `syntax is ok` et `test is successful` |
| `beat` (journaux) | des lignes `Scheduler: Sending due task …` toutes les 60 s (`flash_sales.auto_open_scheduled_sales`, `auto_close_live_sales`) |
| `worker` (journaux) | `Task … succeeded`, aucune ligne `ERROR` |

Puis le test de fumée :

```bash
cd /srv/hayaflash && SMOKE_HOST=<domaine> bash infra/scripts/smoke_test.sh
```

Attendu : zéro échec. Si `celery` reste `stale` ou si un service redémarre en boucle :
**ne pas lancer les tests 11 et 12**, aller au § 8.

---

## 3. Test 11 — une vente programmée s'ouvre toute seule

**But.** Vérifier que Celery beat passe la vente de « Programmée » à « En cours » à son
heure, et que les pages ouvertes se mettent à jour sans qu'on touche à rien (F-184).

**Heure.** Le staging est à l'heure de Bamako (`Africa/Bamako`, UTC+0). Choisir un début
à **H = maintenant + 5 minutes**, arrondi à la minute.

### Étapes

1. Se connecter en vendeuse de test (compte jetable du staging) et créer une vente :
   titre « TEST 11 », début **H**, un produit « SAC TEST » avec **stock 4**.
   Attendu : statut « Programmée ».
2. Relever le numéro et l'état en base :

   ```bash
   $HF exec -T web python manage.py shell -c "from flash_sales.models import FlashSale as F; s=F.objects.order_by('-id').first(); print(s.pk, s.slug, s.status, s.start_time)"
   ```

   Attendu : statut `SCHEDULED`, `start_time` = H.
3. Ouvrir **trois onglets** et ne plus y toucher :
   - A : la boutique publique `/s/<slug-boutique>/` ;
   - B : le détail de la vente côté vendeuse `/seller/flash-sales/<pk>/` ;
   - C : la page publique de la vente `/f/<slug>/`.
4. Attendre H, puis **jusqu'à 90 secondes de plus** (beat passe chaque minute).
5. Sans rien cliquer, regarder les onglets A et B, puis recharger C une fois.
6. Relire la base et les journaux :

   ```bash
   $HF exec -T web python manage.py shell -c "from flash_sales.models import FlashSale as F; s=F.objects.get(pk=<pk>); print(s.status)"
   $HF logs --since=10m worker beat | grep -E "auto_open|Sending due task"
   ```

### Résultat attendu

| Où | Attendu |
|---|---|
| Onglets A et B | rechargés **seuls** vers H : la vente apparaît « En cours / En direct » |
| Onglet C (après rechargement, au plus 60 s de cache) | bouton « Commander » disponible |
| Base | `status = LIVE` |
| Journal `worker` | `auto_open_scheduled_sales : 1 vente(s) ouvertes` |
| Journal `beat` | `Sending due task … auto_open_scheduled_sales` |

**Attention à ce que la page prouve.** La page affiche « en cours » **par l'heure**, même si
Celery est arrêté (règle de visibilité du CLAUDE.md, point 15). La preuve que **Celery**
fonctionne, ce sont deux choses : le statut passé à `LIVE` en base et la ligne de journal.
Test réussi seulement si les deux y sont.

**Échec.** Statut encore `SCHEDULED` plus de 2 minutes après H : `$HF logs --tail=100 beat worker`
(beat arrêté ? worker qui n'écoute pas la file `flash_sales` ?). Noter le message, ne rien
corriger sur le VPS sans accord ; ajouter une ligne au registre des findings.

**Facultatif (fermeture).** À la fin de la vente, lire
`auto_close_live_sales : 1 vente(s) fermées` et vérifier `status = CLOSED`.

---

## 4. Où lire les journaux Celery

```bash
$HF logs --tail=100 worker            # tâches exécutées et erreurs
$HF logs --tail=100 beat              # planification (une ligne par tâche envoyée)
$HF logs --since=10m worker beat | grep -E "auto_open|auto_close|ERROR"
$HF logs -f worker                    # suivre en direct, Ctrl+C pour quitter
```

Les journaux sont ceux de Docker (`json-file`, 20 Mo × 5 fichiers par service).
Messages utiles : `auto_open_scheduled_sales : N vente(s) ouvertes`,
`auto_close_live_sales : N vente(s) fermees`, `Erreur ouverture auto FlashSale …`.

---

## 5. Test 12 — commande pendant une modification de stock, sur PostgreSQL

### 5.1 Version automatique (sur le PC, PostgreSQL jetable)

Ce test vérifie le verrou de lignes (`select_for_update`), que SQLite ignore. Il a besoin de
Docker sur ton PC (jamais du VPS).

```powershell
docker run --rm -d --name hf-pg-test -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine
```

```powershell
cd C:\projets\hf-integration-spec06
C:\projets\hayaflash\.venv\Scripts\python.exe -m pytest --ds=config.settings.test_pg products/tests_adjust_stock_concurrency.py -q -p no:cacheprovider
```

```powershell
docker stop hf-pg-test
```

Attendu : les tests de la classe de concurrence **s'exécutent** (aucun « skipped » pour
cette classe) et passent : `stock_available` égal à la somme des mouvements de stock, jamais
négatif, aucune survente. Le conteneur est supprimé à l'arrêt (`--rm`), il ne reste rien.
Si le port 55432 est déjà pris, arrêter d'abord ce que tu y fais tourner.

### 5.2 Version à deux appareils (sur le staging, PostgreSQL réel)

Réutiliser la vente du test 11 une fois **En cours** (produit « SAC TEST », stock 4).

| Étape | Appareil | Action |
|---|---|---|
| 1 | **1** (ordinateur, vendeuse) | Ouvrir « Publication rapide » de la vente. La grille montre SAC TEST à **4**. **Ne rien envoyer.** |
| 2 | **2** (téléphone, cliente) | Sur `/f/<slug>/`, commander **1** SAC TEST. Le stock réel passe à **3**. |
| 3 | **1** | Sans recharger, mettre le stock à **6** et valider. |
| 4 | **1** | Recharger la grille, mettre le stock à **5**, valider. |

**Attendu.**
- Étape 3 : refus « SAC TEST : le stock a changé pendant ta saisie (il en reste 3) ».
  Rien n'est enregistré : le stock reste **3**, la vente est intacte.
- Étape 4 : accepté (en direct, le stock peut seulement monter) ; le stock passe à **5**.

**Variante, vraie simultanéité (facultative).** Remettre le stock à 1. Les deux appareils
ouvrent `/f/<slug>/` et cliquent « Commander » au même moment. Attendu : **une seule**
commande acceptée, l'autre refusée pour stock insuffisant ; le stock final est **0**, jamais
négatif.

Contrôle en base après le test :

```bash
$HF exec -T web python manage.py shell -c "from products.models import Product as P; p=P.objects.get(name='SAC TEST'); print(p.stock_available)"
```

---

## 6. Contrôle court des sept décisions et du rafraîchissement automatique

Une vendeuse de test (boutique maison) et un téléphone suffisent. Chaque ligne : une action,
un résultat.

| Décision | Action | Attendu |
|---|---|---|
| **F-190** boutique maison | Ouvrir les réglages / l'abonnement du compte maison | « Plan inclus : boutique maison », aucune offre payante affichée |
| **F-191** numéro de paiement | Accueil vendeur ; puis « Modifier » | Le numéro est affiché avec « Modifier » ; le changement demande le mot de passe ; l'aperçu côté cliente le montre |
| **F-192** vente en cours | Dans une vente En cours : ajouter un produit ; retirer un produit **commandé** ; masquer un produit **sans commande** | Ajout accepté ; retrait refusé (« ce produit a déjà été commandé, il ne peut pas être retiré ») ; masquage accepté. Prix déjà en vente non modifiable, stock seulement en hausse |
| **F-192** vente terminée | Ouvrir une vente terminée | « Vente terminée : lecture seule. » et bouton « Dupliquer dans une nouvelle vente » |
| **F-193** lien grossiste | « Publication rapide » d'une boutique invitée par un grossiste | Lien vers le catalogue du grossiste (absent si aucun grossiste invité) |
| **F-194** déconnexion | Se connecter sur deux navigateurs, puis « Déconnexion de tous les appareils » (ou changer le mot de passe) sur l'un | L'autre est déconnecté à son prochain clic |
| **F-195** prix conseillé | Sur un produit importé d'un grossiste, saisir un prix sous le prix conseillé, puis un prix à perte | Alerte avec confirmation (pas de blocage) ; alerte plus forte à perte |
| **F-196** bouton | Tiroir de commande de `/f/<slug>/` | Le premier bouton dit « Commander » |
| **Rafraîchissement (F-184)** | Test 11 | Voir § 3 |
| **F-200** stock | Augmenter le stock d'un produit en vente (8 → 12) | Affichage « 12/12 », barre pleine, jamais « 12/8 » |
| **F-199** marge négative | Côté grossiste, une ligne vendue sous le prix de gros | « Vente à perte » et marge négative affichées, jamais masquées |
| **Prix conseillé figé** | Passer une commande sur un produit importé d'un grossiste, puis lire les dernières lignes de commande :<br>`$HF exec -T web python manage.py shell -c "from orders.models import OrderItem as I; print(list(I.objects.order_by('-id').values_list('advised_price_snapshot', flat=True)[:3]))"` | Un nombre pour un produit grossiste, `None` pour un produit propre |

Tout écart = une ligne au « Registre des findings » de `docs/releases/v1.0.0-rc1.md`, avec
la référence fichier:ligne ; pas de correction « au passage ».

---

## 7. Nettoyage des données de test

Annuler la vente « TEST 11 » et les commandes de test depuis l'interface (action
« Annuler et libérer le stock » pour une commande en attente). Les données du staging sont
jetables ; ne rien supprimer en base à la main.

---

## 8. En cas d'échec : revenir à `c765300` et restaurer la sauvegarde

**Décider d'abord quoi défaire.** Une migration appliquée n'est **pas** annulée par un retour
d'image. Ici c'est sans danger : `orders/0009` ajoute une colonne vide autorisée que l'ancien
code ignore. Restaurer la base n'est donc nécessaire que si les **données** sont abîmées,
pas pour un simple bug d'affichage.

### 8.1 Revenir au code et à l'image précédents

Le script a affiché la commande exacte à l'étape 7/7. Elle équivaut à :

```bash
cd /srv/hayaflash \
  && git checkout --detach c765300 \
  && docker tag hayaflash:previous hayaflash:latest \
  && $HF up -d --no-deps web worker beat \
  && $HF run --rm --no-deps -T nginx nginx -t \
  && $HF up -d --no-deps --force-recreate nginx \
  && $HF exec -T nginx nginx -t
```

Puis `curl -s -H "Host: <domaine>" -H "X-Forwarded-Proto: https" http://127.0.0.1:8020/health/`
doit répondre `"status":"ok"`. Contrôle du commit : `git -C /srv/hayaflash rev-parse --short HEAD` → `c765300`.

### 8.2 Restaurer la base (seulement si les données sont abîmées)

Opération **destructive** : elle écrase la base du staging par la sauvegarde (§ 1.2).

```bash
bash /srv/hayaflash/infra/scripts/restore.sh /srv/hayaflash /srv/backups/hayaflash/<AAAA-MM-JJ_HHMM> --dry-run
bash /srv/hayaflash/infra/scripts/restore.sh /srv/hayaflash /srv/backups/hayaflash/<AAAA-MM-JJ_HHMM>
```

Le script vérifie les empreintes, refait une sauvegarde de l'état courant, demande
**deux confirmations au clavier** (nom du projet, puis le mot `RESTAURER`), arrête
`web worker beat`, rejoue la base avec `pg_restore --clean --if-exists`, redémarre et
contrôle `/health/`. Il n'utilise jamais `down -v` ni `DROP DATABASE`.

Après une restauration, le code doit être celui qui correspond à la base : refaire d'abord le
§ 8.1 si on revient à `c765300`.

---

## 9. Après la recette

- Cocher les tests 11 et 12 dans `docs/releases/v1.0.0-rc1.md` (⬜ → ✅) **avec** leur preuve :
  ligne de journal, capture, sortie de `pytest`. Jamais ✅ sans preuve.
- Ne rien fusionner dans `main` avant ta décision de fin de recette.
- Le conteneur `hf-pg-test` du § 5.1 disparaît à l'arrêt (`--rm`) : rien à nettoyer.

---

## 10. Après les tests 11 et 12 : mettre les fusions sur le staging

> Ajouté le 12/12/2026. À ne commencer que si les tests 11 et 12 sont ✅ sur `6980e9a`
> F-203 (mauvaise image construite) est corrigé dans la branche, à vérifier au § 10.3.
> `main` ne bouge pas. Rien sur la production.

### 10.1 Sur le PC : avancer l'intégration en fast-forward

```powershell
git -C C:\projets\hf-integration-spec06 merge --ff-only try/fusion-dec
git -C C:\projets\hf-integration-spec06 rev-parse --short HEAD
git -C C:\projets\hf-try-fusion rev-parse --short HEAD
git -C C:\projets\hf-integration-spec06 push origin integration/spec06-fil
```

Les deux `rev-parse` doivent donner le même commit : noter **`<cible>`**. Si le `--ff-only`
est refusé, s'arrêter : l'intégration a avancé, la fusion d'essai est à refaire.

### 10.2 Sur le VPS : sauvegarde, fetch, dry-run

Refaire la sauvegarde du § 1.2, puis :

```bash
git -C /srv/hayaflash fetch origin
bash /srv/hayaflash/infra/scripts/deploy_vps.sh /srv/hayaflash --ref origin/integration/spec06-fil --dry-run
```

| Ligne | Valeur attendue |
|---|---|
| Actuel | `6980e9a` |
| Cible | `<cible>` |
| Migrations | `products/0012`, `products/0013` (reprise de la photo principale), `subscriptions/0013`, `studio/0001` à `0005` |
| Autres changements sensibles | `Dockerfile`, `docker-compose.yml`, `docker-compose.production.yml`, `requirements-studio.txt`, `infra/scripts/smoke_test.sh`, `.github/workflows/deploy.yml`, `infra/scripts/deploy_vps.sh` (correction F-203) |

Toute autre ligne sensible = on s'arrête et on lit.

### 10.3 Déploiement, puis HayaStudio

```bash
bash /srv/hayaflash/infra/scripts/deploy_vps.sh /srv/hayaflash --ref origin/integration/spec06-fil
```

Refaire les contrôles du § 2, puis vérifier que le site tourne bien sur son image (F-203) :

```bash
$HF exec -T web python -c "import importlib.util as u; print(u.find_spec('rembg'))"
```

Attendu : `None`. Toute autre réponse = le site tourne sur l'image de HayaStudio : revenir en
arrière (§ 10.5). Au premier déploiement, c'est encore l'ancien script qui construit l'image ;
le dernier étage du `Dockerfile` (`site`) est là pour ce cas.

HayaStudio reste **coupé** tant que ce qui suit n'est pas fait
(le VPS héberge aussi la production et `services.symain.africa` : vérifier la mémoire libre,
et choisir un moment sans vente en cours).

1. `free -h` : il faut au moins 1 Go disponible pour le worker de détourage.
2. Construire son image (long : dépendances et modèle) :

   ```bash
   docker build --target studio -t hayaflash-studio:latest /srv/hayaflash
   ```

3. Dans `/srv/hayaflash/.env`, ajouter `STUDIO_ENABLED=true` (à la main).
4. Recréer les services, puis démarrer le worker de détourage :

   ```bash
   $HF up -d --no-deps web worker beat
   $HF --profile studio up -d --no-deps worker-studio
   $HF --profile studio logs --tail=30 worker-studio
   ```

### 10.4 Contrôle court

| Sujet | Action | Attendu |
|---|---|---|
| Photos multiples | Sur un produit, ajouter deux photos, changer la principale, ouvrir `/f/<slug>/` | La principale s'affiche en tête ; les deux photos sont visibles |
| Envoi groupé | Publication rapide : envoyer `nom-du-produit__dos.jpg` | Proposé sur le bon produit, vue « Dos », rien d'écrit avant confirmation |
| Vente en cours | Ajouter une photo à un produit en vente | Accepté ; prix et stock inchangés |
| HayaStudio | Importer une photo, détourer, « Ajouter au produit », télécharger | Fond enlevé ; photo sur le produit ; fichier `produit__vue.jpg` |
| Charge | Pendant un détourage : `docker stats --no-stream` | `worker-studio` sous 1 Go ; les autres services répondent |
| Couleurs | Accueil, page de vente, HayaStudio, affiche | Même rouge `#FF4D2E` |

### 10.5 Retour arrière

- **Couper HayaStudio seulement :** `STUDIO_ENABLED=false` dans `.env`,
  `$HF up -d --no-deps web worker beat`, puis `$HF --profile studio stop worker-studio`.
- **Revenir à `6980e9a` :** commande affichée par le script à l'étape 7/7. Les nouvelles colonnes
  ont une valeur par défaut en base ou acceptent le vide, et les tables `studio` sont ignorées
  par l'ancien code : la restauration de la base n'est pas nécessaire pour un simple retour d'image
  (lu dans les migrations, non rejoué).
