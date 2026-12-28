# Corrections du 27/12 (essais sur téléphone) — journal

Branche `task/corrections-essais`. Spec : `docs/specs/LOT_E_SPEC.md` § Corrections du 27/12.
Ni poussé, ni fusionné, ni déployé. `HAYAFLASH_SIMPLE_PRODUCT` et `HAYAFLASH_HEADLINES` restent faux
par défaut.

## Fait

1. **Familles et types** : liste validée en base (`ProductFamily`, `ProductType`, migrations
   `products.0014` schéma et `0015` données, réversible), réglable dans l'admin ; secours sur
   `products/catalog_defaults.py` si la table est vide ou illisible.
2. **Marque** : plus aucune proposition ; champ libre facultatif dans « Plus d'options ».
3. **Couleurs** : plusieurs ; une seule dans le nom, plusieurs dans la description.
4. **Corbeille** en Publication rapide simple et sur la fiche produit
   (`products/services/deletion.py`, partagé avec l'API) ; double envoi empêché.
5. **Prix « 0 »** : `ProductForm` reprenait la valeur par défaut du modèle (`Product.price = 0`).
   Champ vide en mode simple.
6. **Vignettes** sur `/s/` (cinq au plus, sans prix, `loading="lazy"`, dans l'ETag, une requête).
7. **Test du dimanche** : le titre proposé pour le lendemain (« La mode de lundi matin ») était
   l'ancien titre du test. Horloge figée un mardi ; pas de défaut du code.

## Décisions

- Sans historique, la famille du type de la vente est préselectionnée ; type « autre » : aucune.
- Chaque type a un identifiant fixe : un renommage dans l'admin ne le détache pas.
- On désactive dans l'admin, on ne supprime pas. « Autre » est ajouté par le code.
- Nouveaux pluriels : « Encens (wusulan) » donne « Encens », « Voile/Hijab » donne « Voiles ».
- La ligne de produits coûte une requête de plus (noms des types), quel que soit le nombre de ventes.
- Le choix d'un type exige sa famille ; « Pour qui » et couleur sans objet sont ignorés.

## Textes nouveaux

« Famille » · « Marque (facultatif) » · « Couleurs : Noir, Blanc » · « Supprimer le produit » ·
« Supprimer ce produit » · « Supprimer définitivement ce produit ? Impossible de revenir en arrière. » ·
« « X » supprimé. » · « … décochez « En vente » à la place. » · admin : « Familles d'articles ».

## Contrôle à l'écran

Aucun navigateur ni serveur : HTML contrôlé par les tests, JS par un essai `node` hors dépôt
(familles, tailles enfant, couleurs, double envoi). Coupé : HTML de « Nouveau produit », « Modifier »,
Publication rapide et `/s/` comparé avant/après, identique (hors jeton de suivi aléatoire).

**À vérifier sur téléphone (360 px)** : grille des familles, changement de famille, icônes,
corbeille, vignettes.

## Points ouverts

- `/f/` avant l'ouverture ne montre que le nombre d'articles ; les vignettes de `/s/` montrent
  désormais les photos des ventes à venir (sans prix). À confirmer.
- Saisie assistée par l'équipe, import grossiste : non concernés.
- Pas de garde côté serveur contre deux envois séparés (seul le double appui est bloqué).

- Non modifié, à traiter à part : la suppression d'un produit ne supprime pas ses fichiers
  médias ; le cas d'un produit importé d'un grossiste (Distrib) n'a pas de traitement propre.

## Retour arrière

`HAYAFLASH_SIMPLE_PRODUCT=false` : écrans et `/s/` d'avant. Les tables peuvent rester ; sinon
`python manage.py migrate products 0013` (perd les réglages de l'admin, pas les produits).

## Vérifications

- Suite complète (`pytest --ds=config.settings.test -n auto`, sans `DISTRIB_ENABLED`) :
  3473 réussis, 10 ignorés, 1171 sous-tests, 8 min 27 s.
- `ruff check . --select E,F,W --ignore E501` : propre. `makemigrations --check` : aucun changement.
- Aucun build (pas de reconstruction Tailwind ; `static/css/hf-thumbs.css` à part).
- Méthode : le code a été écrit avant les nouveaux tests (écart au TDD).

## Corrections après relecture et contrôle à l'écran (TDD : tests rouges puis code)

- Vignettes `/s/` : miniatures 200 px (`core/services/thumbnails`), photo illisible ignorée.
- Publication rapide : retour arrière pendant « Publication... » recharge la page.
- Migration `0015` : crée les familles de départ absentes, sans toucher aux existantes.
- Familles et types : grille à deux colonnes à 360 px, mots entiers (non revu à l'écran).
- « Nouveau produit » : envoi hors ligne bloqué avec message ; coupure pendant l'envoi : bouton
  réactivé avec message. Un réseau qui traîne sans se couper n'est pas détecté.
- Suppression refusée : messages propres au mode simple (« Décoche « En vente »… ») ; pas de
  corbeille sur la fiche quand le refus est certain. Grille avancée : messages inchangés.
- Publication rapide : retoucher la famille choisie n'efface rien.

Textes : « Pas de connexion. Vérifie ton réseau puis réessaie. » · « Connexion coupée. Vérifie ton
réseau et ta vente avant de réessayer. » · « Supprimer définitivement « X » ? Impossible de revenir
en arrière. »

Suite complète après ces corrections : 3478 réussis, 10 ignorés, 1171 sous-tests, 8 min 33 s ; `ruff` propre.

## Essai sur staging du 28/12

- Retour arrière après « Publier » : la page rechargée proposait de republier. Aucun doublon
  (vérifié en local : deux produits avant et après). Mode simple : bouton « Tout est publié »,
  désactivé tant que rien n'a changé (`editState` / `publishCount`, `static/js/hf-seller.js`).
  Essai `node` hors dépôt (échec avant, réussite après).
- Titre « Famille » renommé « Famille de produits » (demande d'Alex).
- Suite complète : 3478 réussis, 10 ignorés ; ruff propre.
