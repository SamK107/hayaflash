# JOURNAL O — Fixer kombu==5.6.2 (contenu de la PR #110)

Branche : `task/o-kombu-pin`, depuis `integration/v2` (db7526c). Worktree `C:\projets\hf-o`. Pas de push, pas de fusion. Aucune action sur staging ou production.

## Constat de départ (rapporté par le mainteneur)
Staging : kombu 5.7.0, worker en redémarrage. Prod : kombu 5.6.2, worker sain.

## Décisions (28/11/2026)

| Décision | Raison | Alternative écartée |
|---|---|---|
| Reprendre de la PR #110 les deux lignes de `requirements.txt` (commentaire et `kombu==5.6.2`), entre `celery` et `redis` | Lignes ajoutées identiques, vérifiées par `diff` avec `gh pr diff 110` | Cherry-pick : la PR modifie aussi le registre, hors périmètre |
| `requirements-dev.txt` inchangé | Il commence par `-r requirements.txt`, donc hérite de la version figée ; il ne cite pas kombu | Répéter la version |
| `billiard`, `amqp` non figés | D'après la PR, kombu seul suffit ; confirmé ici avec billiard 4.3.2 et amqp 5.4.2 | Figer toutes les dépendances de Celery : tâche à part |
| Installation dans un venv neuf Python 3.12 (scratchpad) | Même version majeure que le `Dockerfile` ; Python global et `.venv` du dépôt non modifiés | Installer dans l'environnement global |
| Essai du worker dans un conteneur Linux jetable avec Redis jetable | Le défaut est observé après la connexion à Redis, en prefork : `memory://` ou Windows ne le prouveraient pas | Utiliser le Redis de la pile locale `hayaflash` |

## Vérifications

- `pip install -r requirements.txt` : succès. `pip check` : « No broken requirements found. » (aussi après `requirements-dev.txt`).
- `pip-audit -r requirements.txt --desc on` (pip-audit 2.10.1) : « No known vulnerabilities found ».
- Versions : celery 5.4.0, kombu 5.6.2, redis 5.2.1, billiard 4.3.2, amqp 5.4.2.
- Suite complète `pytest --ds=config.settings.test`, sans `DISTRIB_ENABLED`, Windows, Python 3.12.10 : 2432 réussis, 7 ignorés, 1 xfail, 0 échec (693 s).
- Lint : aucun fichier Python modifié.

## Démarrage du worker
Conditions : image `python:3.12-slim`, `pip install -r requirements.txt` dans le conteneur, dépôt monté en lecture seule, `redis:7-alpine` jetable sur un réseau Docker dédié, `config.settings.dev`. Commande du compose : `celery -A config worker -l info -c 4 -Q default,flash_sales,notifications` (seul `-n` ajouté pour le ping).

| Essai | Résultat |
|---|---|
| kombu 5.6.2 | En marche après 25 s, `inspect ping` : `pong`, arrêt propre (« Warm shutdown ») |
| Témoin : kombu 5.7.0 dans le même conteneur | Arrêt `exit=1` après l'avertissement `broker_connection_retry` |

Le témoin reproduit le symptôme de staging. Conteneurs et réseau de l'essai supprimés ; les autres conteneurs du PC n'ont pas été modifiés.

## Non fait / risques
- Image de production (`Dockerfile`) non construite ; staging non redéployé.
- La CI ne démarre pas de worker réel : une future levée de la version figée doit être essayée à la main.
- Registre non modifié. **Conflit de numéros à résoudre avant fusion** : sur `integration/v2`, F-170 désigne l'écart staging/prod ; sur `fix/kombu-pin` (PR #110), F-170 désigne l'audit CVE et F-171 le défaut kombu. Le commentaire de `requirements.txt` cite F-171, absent du registre de `integration/v2`.
- La PR #110 vise `main` : les mêmes lignes arriveront par les deux branches.

## Validation par le fondateur
Après un redéploiement sur staging (action du mainteneur), dans `/srv/hayaflash` :

```bash
docker compose -f docker-compose.production.yml exec -T web pip show kombu
docker compose -f docker-compose.production.yml ps worker
```

Attendu : version 5.6.2, worker en marche puis « healthy », sans redémarrage ; vérifier aussi `/health/`.
