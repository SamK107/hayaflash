# Journal du lot B (vente assistée, plages du marché)

Branche `task/vente-assistee`. Spec `docs/specs/LOT_B_SPEC.md` (§ 6 fait foi).

## Avancement

| Tâche | État |
|---|---|
| T1 Aperçus enregistrés | fait |
| T2 Phrases de titre | fait |
| T3 bis Plages du marché | fait |
| T3 Créneaux et valeurs par défaut | fait |
| T4 Champ, migration, description | fait |
| T5 Suivi des produits, marquage manuel | fait |
| T6 Formulaire assisté | fait |
| T7 Vue et interrupteur | fait |
| T8 Écran mobile | fait (contrôle visuel 375 px à faire par le pilote) |
| T9 Refaire ma dernière vente | fait |
| T10 Fin de lot | fait |

## Décisions

- T1 : la perte des aperçus ne touchait que la création (à la modification, le formulaire écrivait déjà sur
  l'instance) ; `teasers` est tout de même passé explicitement aux deux services.
- T2 : les créneaux « midi / soir » sont remplacés par le moment du début (matin, après-midi, soir), spec § 6.2.
- T3 bis : migration `flash_sales.0017_marketwindow`. Sans plage **active** (table vide ou tout désactivé), les
  valeurs de départ servent : une case décochée par erreur ne bloque pas toutes les ventes et ne lève pas la
  règle. Alternative écartée : « tout désactivé = marché fermé ».
- T3 bis : deux plages voisines ne sont pas fusionnées ; une plage ne passe pas minuit.
- T3 bis : l'ouverture (manuelle ou automatique) n'applique jamais les plages (plan) ; une ouverture manuelle
  en avance peut donc démarrer une vente hors plage.
- T3 bis : « Dupliquer » (dates provisoires J+1) se décale à l'ouverture suivante quand J+1 tombe hors plage et
  que l'interrupteur est activé ; sinon le bouton serait refusé la plus grande partie de la journée.
- T4 : migration `flash_sales.0018_flashsale_description_auto`.
- T5 : texte affiché inchangé = la valeur en base est gardée ; « vidée = automatique » ne vaut que pour un texte
  qui existait (une ancienne vente sans description n'est jamais convertie).
- T5 : interrupteur coupé, un texte modifié arrête quand même le suivi (sinon il serait réécrit à la réactivation) ;
  un texte vidé ne redevient pas automatique.
- T5 : admin, si un produit est ajouté entre l'ouverture et l'enregistrement d'une vente automatique, l'ancien
  texte reposté compte comme une modification (cas rare, réservé à l'équipe ; non traité).
- T6 : un « Quand ? » périmé (page restée ouverte) donne « Ce moment est passé : choisis un autre moment. »
  (remplace « Ce soir est passé », les créneaux fixes étant abandonnés). La valeur postée est la date du début
  de plage, pas sa position : un envoi tardif ne glisse jamais sur la plage suivante.
- T6 : la durée d'une heure n'est raccourcie que si elle vaut « 1 heure », l'interrupteur des plages activé,
  et s'il reste au moins 15 min dans la plage.
- T6 : « Autre » propose les titres génériques (§ 4.1, colonne « Autre »).
- T7 : interrupteur `HAYAFLASH_ASSISTED_SALE` (faux). La modification garde l'écran actuel.
- T8 : « Plus d'options » est un `<details>` natif ; la couverture est un sélecteur de fichier natif ; aucune
  reconstruction de Tailwind (`static/css/hf-sale-assist.css`).
- T8 : titre pré-choisi avant tout choix = proposition générique (« La mode en vente ») ; avec JavaScript, le
  choix d'un créneau la remplace tant que le titre n'est pas saisi. Sans JavaScript, le titre générique reste.
- T8 : changer le type dans « Plus d'options » ne change pas les titres proposés à l'écran.

### Contrôle visuel à faire (375 px, `HAYAFLASH_ASSISTED_SALE=true`)
1. `/seller/flash-sales/create/` : « Refaire » (si vente passée), « Quand ? » 4 gros boutons en 2 colonnes, aucun
   coché ; titre ; 2 idées ; « Plus d'options » fermé ; « Publier » ; aucun défilement horizontal.
2. Choisir un créneau : le titre suit ; saisir un titre puis changer de créneau : il ne bouge plus ; toucher une
   idée : elle passe dans le titre.
3. « Autre » affiche le champ date et heure ; il disparaît avec un autre choix.
4. « Plus d'options » : durée personnalisée, enregistrement audio (démarrer, arrêter, écouter, supprimer),
   photo depuis caméra ou galerie.
5. Publier sans choisir « Quand ? » : « Choisis quand vendre. » sous le bloc ; les saisies restent.
6. Console : aucune violation CSP ni erreur Alpine.
7. « Refaire » : champs repris, miniature de la couverture, puis retour sur la page de la vente.
- T9 : « Refaire » reprend le titre et les aperçus ; « Dupliquer » est inchangé (hors décalage de T3 bis), mais la
  copie garde `description_auto` pour continuer à suivre ses produits.

## Fin de lot (T10)

- `ruff check . --select E,F,W --ignore E501` : propre.
- `manage.py check` : aucun problème. `makemigrations --check --dry-run` : aucun changement.
- Suite complète (`pytest --ds=config.settings.test`, sans `DISTRIB_ENABLED`) : 3166 réussis, 10 ignorés,
  1021 sous-tests, 837,99 s (13 min 57). Aucun build.

## Retour arrière

- `HAYAFLASH_ASSISTED_SALE=false` et `HAYAFLASH_MARKET_WINDOWS_ENABLED=false` (valeurs par défaut), puis
  recréer `web`. Les textes déjà générés restent. Migrations 0017 et 0018 additives : un retour du code ne
  demande pas de retour de migration.
- La correction des aperçus (T1) n'est pas sous interrupteur.

## Points ouverts

- Ouverture manuelle en avance : une vente peut démarrer hors plage (voir T3 bis).
- Contrôle visuel à 375 px à faire (liste ci-dessus) ; le JavaScript n'a aucun test automatique.
- Exemple d'environnement : le mainteneur doit ajouter les deux variables.

## Texte proposé pour CLAUDE.md (réservé au pilote)

> **Vente assistée et plages du marché (lot B)** : `HAYAFLASH_ASSISTED_SALE` (faux) remplace l'écran de création
> par « Quand ? » (`flash_sales/forms_assisted.py`) et fait suivre la description aux produits
> (`FlashSale.description_auto`, `services/description.py`, `flash_sales/signals.py`) ; un `queryset.update()`
> sur le prix ou l'état d'un produit ne déclenche pas le recalcul. `HAYAFLASH_MARKET_WINDOWS_ENABLED` (faux) :
> les ventes doivent tenir dans une plage (`MarketWindow`, admin ; sans plage active : 9 h – 12 h et 17 h – 00 h),
> contrôlé à la création et au changement d'horaires, jamais à l'ouverture.

## Corrections après revue indépendante

- I1 : un titre proposé pour un autre moment (créneau expiré) ou un autre type est remplacé par la proposition de
  même rang, à l'affichage et à la publication ; seul un titre saisi est « typed ». Conséquence : sans
  JavaScript, le titre générique pré-choisi devient la proposition du créneau choisi (remplace la note T8).
- I2 : une ouverture en avance déplace les horaires, les plages s'appliquent (interrupteur activé) ; l'ouverture
  automatique et l'ouverture à l'heure prévue ne sont pas contrôlées. Ferme le point ouvert « ouverture en
  avance » et remplace la décision T3 bis correspondante.
- M1 : plages qui se recoupent, la fermeture la plus tardive compte.
- M2 : changer le type de produits change le titre proposé (écran et serveur) ; remplace la note T8.
- M3 : écran assisté, durée personnalisée désactivée et ignorée hors « custom ». **Ancien écran
  (`create.html`) non modifié** : son champ masqué garde `min=15` / `max=120` et peut bloquer l'envoi.
- M4 : le recalcul verrouille la vente (`select_for_update`) et relit `description_auto` avant d'écrire.
- M5 et M6 : à noter ici seulement ; leur contenu n'a pas été transmis à l'agent d'implémentation. À compléter
  par le pilote.

Après corrections (commit `7e90724`) : suite complète 3183 réussis, 10 ignorés, 1021 sous-tests, 903,02 s
(15 min 03), sans `DISTRIB_ENABLED` ; ruff propre ; aucune migration nouvelle.

## M5 et M6 (revue, non corrigés)

- M5 : `flash_sales/signals.py` programme un recalcul par enregistrement (publication rapide de 30 lignes :
  environ 90 requêtes après la transaction). Piste : un seul recalcul par vente et par transaction.
- M6 : admin, si un produit est ajouté pendant qu'on modifie une vente automatique, l'ancien texte reposté
  passe pour une saisie et la vente garde le vieux texte.

## Contrôle à 375 px (pilote, 26/12, serveur local, compte de test)

Vérifié : 4 boutons sur 2 colonnes, aucun coché, « Plus d'options » fermé, pas de défilement horizontal ;
« Choisis quand vendre. » ; titre qui suit le créneau puis le type de produits ; durée personnalisée
désactivée hors « custom » ; publication puis page d'ajout de produit ; aucune erreur en console.
Non vérifié : « Autre », audio, photo, « Refaire », refus après créneau expiré, vrai téléphone.
