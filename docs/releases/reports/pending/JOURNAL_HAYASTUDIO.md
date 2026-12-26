# Journal HayaStudio V1

## 10/12/2026 — nommage des téléchargements

- Une photo traitée rattachée à un produit se télécharge sous `nom-du-produit__vue.jpg` (ou
  `.webp`), avec `-2`, `-3` pour un doublon dans le même lot (hors lot : pour la même photo).
- Vue lue dans le nom de la photo d'origine (face, dos, detail, porte), sinon `libre`.
- Sans produit rattaché, et pour les affiches : nom inchangé, `hayastudio-<id>`.
- Code : `studio/services/naming.py` ; tests : `studio/tests.py::DownloadNameTests`.
- Vérifié contre `parse_studio_name` de `task/multi-images` : les noms produits sont relus avec
  le bon produit et la bonne vue.

### À faire à la fusion avec `task/multi-images`

La convention est écrite à deux endroits : `studio/services/naming.py` la **produit**,
`products/services/photo_matching.py` la **lit**. Il faut une seule fonction commune pour
produire et lire ces noms (séparateur, liste des vues, forme du nom de produit).

## 10/12/2026 — bras visible sur une photo portée

Pas de correction en V1 (le modèle garde tout le premier plan). Conseil ajouté dans Studio :
« Pour un détourage propre, photographie le produit seul. »

## 14/12/2026 — import fiable

- Réduction à 2 000 px dans le navigateur, envoi une photo par requête avec reprise (SPEC_09 §14).
- Limite affichée alignée sur le validateur (5 Mo) ; écart lot (50) / quota (30) annoncé.
- Charte présélectionnée sur la page photo et la page lot.
- Essai navigateur local (base jetable) : lot de 50 avec 1 fichier illisible, 1 coupure et 1 réponse
  perdue : 49 photos, aucun doublon, photo EXIF orientation 6 enregistrée droite.
- Non essayé : vrai téléphone, réseau mobile. Le script navigateur n'a pas de test automatique.
- **Reste à faire avant d'activer HayaStudio** (`STUDIO_ENABLED` reste à `false`) : essai sur un vrai
  téléphone, en réseau mobile (lot de photos, coupure puis reprise).

## 26/12/2026 — reprise sur la branche `task/hayastudio-reprise`

- Reprise de `4702bd6` (import fiable). Conflit dans `studio/tests.py` : les deux séries de tests sont
  gardées. Fusion automatique fautive dans `studio/views.py` (argument `to_process` en double) : le
  booléen `to_process` (réglage déplié) reste, le nombre de l'alerte de quota devient `to_process_count`.
- F-229 : l'étage `studio` copie désormais `requirements.txt` à côté de `requirements-studio.txt`.
  Test `core/tests_docker_target.py::StudioStageRequirementsTests` vu en échec avant correction.
  `docker build --target studio` réussi sur le PC (image de 1,58 Go). Image non démarrée, non mesurée.
- `STUDIO_ENABLED` reste à `false`. Cible par défaut, compose et scripts de déploiement inchangés.
- Vu à la relecture, non corrigé : sur l'accueil, le formulaire d'import garde `data-studio-submit` ;
  si l'envoi est refusé avant de partir (aucune photo, trop de photos), `hf-studio.js` laisse le bouton
  « Importer » désactivé. À corriger avant activation.
