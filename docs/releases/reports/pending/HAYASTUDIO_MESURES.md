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


---

# Essai sur 28 vraies photos (06/12/2026, mesure locale)

Jeu : 28 photos fournies par Alex (10 `.jpeg` de WhatsApp, 18 `.jpg` dont photos de téléphone), dossier hors dépôt `C:\projets\hf-photos-test`.
**Les photos et leurs avant/après ne sont pas dans le dépôt** (copies de travail dans le dossier temporaire de la session). Même PC, même méthode,
un modèle par processus, image réduite à 2 000 px avant détourage. **Pas de mesure sur le staging.**

| Modèle | Temps moyen | p95 / max | Pic RAM (Windows) | RAM après chargement | Images sans détourage exploitable (<5 % d'alpha) |
|---|---|---|---|---|---|
| silueta | 1,62 s | 2,08 s / 2,2 s | 847 Mo | 225 Mo | 0 / 28 |
| u2netp | 0,64 s | 0,78 s / 0,81 s | 781 Mo | 187 Mo | 0 / 28 |

(Critères SPEC_02 : 95 % des images en moins de 10 s : **tenu** ; pic sous 1,2 Go : **tenu** sur ce PC, à confirmer en conteneur 1 Go.)

## Qualité observée (revue visuelle des planches ; silueta : les 28, u2netp : les 10 premières)

**Bien réussi avec silueta** : flacons et bouteilles devant une étagère encombrée (8 photos WhatsApp), sacs seuls, montres, chaussures seules ou en paire sur un sol,
robe étalée sur un lit, claquette et basket photographiées au téléphone.

**Limites (silueta)** :
- scènes avec **plusieurs objets ou un portant** (penderies, vêtements sur un lit avec accessoires) : le produit est coupé ou fragmenté ; sur une penderie d'ensemble le résultat est inutilisable ;
- **vêtement posé sur un tapis ou un drap texturé** : bords bavés et restes de fond ;
- **pompes de flacons** : la pointe de la pompe est parfois estompée ;
- objets annexes proches du produit (briquet, câble, portefeuille) : gardés ou à moitié effacés.
Dans tous ces cas le repli (garder l'original) ne se déclenche pas car l'alpha n'est pas vide : **c'est à la vendeuse de voir l'aperçu avant d'appliquer** (c'est le parcours prévu : aperçu, puis Garder / Ignorer).

**u2netp (10 premières)** : plus rapide, mais bords plus flous et plus de résidus (plante, câble, ombres) ; sur la penderie, résultat un peu moins mauvais pour un seul vêtement, moins bon pour le reste. Qualité nettement inférieure sur les produits à contour fin.

## Conclusion

1. **silueta confirmé** comme modèle par défaut : qualité acceptable pour des photos de produit isolé (le cas d'usage visé), 1,6 s par image, pic < 0,9 Go.
2. **u2netp** reste possible en repli si la RAM du conteneur 1 Go posait problème (pic 0,78 Go) ; gain de temps sans intérêt (silueta déjà rapide).
3. À ajouter au guide de prise de vue (SPEC_07 A3) : un seul produit dans le cadre, fond uni ou peu chargé, pas d'objets autour. À afficher aussi dans HayaStudio quand l'alpha détecté est très faible ou très fragmenté (amélioration possible, non faite).
4. Prochaine mesure utile : dans le conteneur `worker-studio` du staging (limite 1 Go), après accord et après le déploiement de SPEC_06.


---

# Avertissement de détourage douteux (07/12/2026)

Règle (`studio/services/quality.py`) : **au moins 2 morceaux** d'au moins 3 % de la surface, **ou plus de 18 % de pixels semi-transparents**, sur le masque
réduit à 128 px (environ 20 ms par image). Avertissement seul : rien n'est bloqué, l'image n'est pas remplacée.

Résultat sur les 28 photos (classement visuel fait par Claude, **confirmé par Alex le 07/12/2026**) :

| Classement visuel | Nombre | Signalées |
|---|---|---|
| Ratées | 6 | 6 |
| Discutables | 4 | 1 (`Sac2`) |
| Bonnes | 18 | 0 |

**Correction du 07/12** : un premier relevé donnait 5 sur 6, car il mesurait des masques réduits à 512 px. Le tableau ci-dessus est relevé sur les détourages
en pleine résolution de travail (2 000 px), comme dans l'application ; `Habit4` y est signalée (2 morceaux).

**Limites** : le seuil a été réglé **sur ces mêmes 28 photos** (marge étroite : 0,16 au plus pour les bonnes, 0,21 au moins pour les floues) ;
il doit être revérifié sur d'autres photos. Un détourage faux mais net (mauvais objet gardé) n'est pas détecté.
