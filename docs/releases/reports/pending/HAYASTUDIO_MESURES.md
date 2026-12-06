# HayaStudio V1 — mesures de détourage (point d'arrêt après S2)

Date : 2026-12-06. **Mesure LOCALE** (PC de développement Windows 11, CPU, onnxruntime 1.32, rembg récent, Python 3.11).
**Aucune mesure sur le staging** (accord d'Alex requis, règles SDD). Script : `scripts/studio_benchmark.py`.
Jeu d'essai : 10 photos de démo (`demo_assets/produits`) — habit uni/brodé, wax, chaussures, sacs, parfums, cosmétiques.
**Limite importante** : ce sont des photos de studio sur fond clair, plus faciles que de vraies photos de téléphone.
À refaire avec 20 vraies photos de boutiques avant toute décision finale.

## Résultats (10 images, 1 modèle par processus)

| Modèle | Poids | Temps moyen / max | 1er chargement | RAM après chargement | **Pic RAM** |
|---|---|---|---|---|---|
| u2netp | 4,6 Mo | 0,9 s / 1,2 s | 3 s | 194 Mo | 797 Mo |
| silueta | 44 Mo | 2,2 s / 2,9 s | 65 s (téléchargement) | 231 Mo | 862 Mo |
| isnet-general-use | ~179 Mo | 4,5 s / 5,5 s | 1 s | 531 Mo | **1 719 Mo** |

Pic = « peak working set » Windows du processus entier (images 2 000 px + Pillow + ONNX) ; sous Linux/Docker les chiffres
seront différents (à mesurer) mais l'ordre de grandeur reste.

## Qualité (voir `hayastudio_exemples/planche_*.jpg`, un avant/après par produit dans chaque dossier modèle)

- isnet-general-use et silueta : détourage propre sur chaussures, sacs, habits, cosmétiques ; sur le flacon noir/or posé devant
  un décor, isnet garde une traînée d'ombre au sol, silueta est plus net. u2netp : voir sa planche (bords plus grossiers attendus).
- Aucune image n'a déclenché le repli sur l'original.
- Ombre portée et recadrage centré (85 %) corrects sur les 10.

## Constats

1. **isnet-general-use dépasse le budget** : pic 1,7 Go local contre 1 Go (staging) / 1,5 Go (prod) de SPEC_02 et critère « < 1,2 Go ».
2. **silueta** : qualité équivalente sur ce jeu, 2× plus rapide, ~0,9 Go de pic : **candidat recommandé**, sous réserve du test sur vraies photos.
3. Le Dockerfile télécharge isnet au build : à changer selon la décision (variable `STUDIO_REMBG_MODEL`, ligne `new_session(...)` du stage `studio`).
4. Réduire la taille de travail (2 000 px → 1 024 px avant IA, comme SPEC_02) diminuerait la RAM : à tester.

## Reste à faire (nécessite l'accord d'Alex)

Mesure staging : build de l'image `studio`, `docker compose --profile studio up worker-studio`, `docker stats` pendant 10 traitements
à la suite, `free -h`, `vmstat 1 5` (SPEC_02 §12). Procédure proposée, non exécutée.
