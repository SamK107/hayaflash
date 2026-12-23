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
