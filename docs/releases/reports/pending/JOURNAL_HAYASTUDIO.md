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
« Pour un détourage propre, photographiez le produit seul. »
