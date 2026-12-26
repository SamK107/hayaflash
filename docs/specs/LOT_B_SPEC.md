# Lot B : créer une vente flash sans rien rédiger (SPEC)

Branche : `task/vente-assistee`. Page : `/seller/flash-sales/create/`, mobile d'abord.
Source du besoin : `Claude outputs/PROMPT_MACRO_HayaFlash.md`, « Lot B ». Plan : `LOT_B_PLAN.md`.

## 1. Constats (code lu)

| Sujet | Constat | Référence |
|---|---|---|
| Vue | Paywall si quota atteint, puis `FlashSaleForm` + `create_flash_sale`, audio, invite PWA, redirection vers le détail | `flash_sales/views.py:85-147` |
| Modification | Même gabarit `create.html`, `update_flash_sale` (ventes `SCHEDULED` seulement) | `flash_sales/views.py:180-212`, `services/crud.py:88-124` |
| Formulaire | Champs : titre, description, teasers, début, zone, type, couverture, plafond, durée (60 / 120 / 15-120 min) | `flash_sales/forms.py:12-117` |
| Type par défaut | Déjà repris de la boutique ; vide = hérité | `forms.py:122-126`, `models.py:146-149` |
| Début passé | Formulaire : tolérance 5 min ; service : refus strict | `forms.py:156-162`, `services/crud.py:52` |
| Description | 500 caractères au plus | `forms.py:22,164-172` |
| Service | `create_flash_sale` : boutique suspendue, dates, règles, `full_clean` | `services/crud.py:30-70` |
| Durée max 2 h | `check_duration` | `services/rules.py:58-66` |
| 3 ventes par jour | hors `CANCELLED`, jour de Bamako | `rules.py:69-93` |
| Chevauchement | strict ; vente fermée libère le créneau à `closed_at` | `rules.py:96-138` |
| Quota mensuel | fail-closed ; FREE 3 / MEDIUM 10 / PRO illimité | `rules.py:41-55`, `subscriptions/services/limits.py:29-87` |
| Modèle | `title` 255, `description`, `delivery_zone` 200, `category`, `max_orders`, `teasers`, `cover_image`, `description_audio` ; aucun indicateur « description automatique » | `flash_sales/models.py:29-103` |
| Zones boutique | `SellerProfile.delivery_zones` (500 car.), `category` | `accounts/models.py:125-137` |
| Duplication | `clone_flash_sale` : J+1, 2 h, « Copie de … », recopie les produits, pas les teasers | `services/crud.py:127-168` |
| Saisie assistée | `AssistSaleForm` hérite de `FlashSaleForm` : ne pas changer le comportement de la classe mère | `assist/forms.py:15-31` |
| HayaStudio | simple lien vers `flash_sales:create`, rien à changer | `studio/views.py:432` |
| Titre actuel | Exemples tournants qui promettent « Promo -50% », « Nouvelle arrivage », marque « Gucci » | `templates/flash_sales/create.html:61-71` |
| Ajout produits | un par un (`products:create`, retour au détail) ou grille (`products:quick_publish`) | `products/urls.py`, `products/views.py:56-84,190` |

Règle de stockage : `description` est lue à plusieurs endroits (page publique, balise meta,
lecture vocale, API, détail vendeur). Le texte généré est donc **enregistré** dans ce champ.

## 2. Écarts entre le prompt et le code

1. **Bug existant : les « Aperçus » (teasers) saisis sont perdus.** Le formulaire les valide, mais ni
   la création ni la modification ne les transmettent (`views.py:125-135,195-206` ; `services/crud.py:30-42,97-106`).
   Proposition : corriger dans ce lot (tâche 1), car le prompt les range sous « Plus d'options ».
2. **« Sacs » n'existe pas dans les données.** Types : mode, chaussures, beauté, électronique, alimentation,
   maison, autre (`core/choices.py`). Impossible d'écrire « Les sacs de ce soir » ou « 8 sacs » sans inventer :
   les phrases ci-dessous utilisent le type (« La mode ») et « article ».
3. **Titre figé.** « … de demain soir » deviendrait faux le jour de la vente : pour demain, le nom du jour est écrit.
4. **« Refaire ma dernière vente »** : la duplication actuelle fixe la date elle-même et renvoie vers la modification.
   Elle doit accepter la date choisie (paramètres facultatifs, comportement actuel inchangé).
5. **Au moment de publier une vente neuve, il n'y a aucun produit** : la description est vide (ou la seule
   phrase de livraison) puis se remplit à l'ajout des produits.

## 3. Comportement attendu

### 3.1 L'écran (création seulement ; la modification garde l'écran actuel)
- Ordre : « Refaire ma dernière vente » (s'il existe une vente non annulée) ; « Quand ? » en 4 gros boutons,
  **aucun présélectionné** ; titre pré-choisi avec 2 autres propositions ; « Plus d'options » fermé ; « Publier ».
- Créneaux (heure de Bamako) : Ce soir = aujourd'hui 19 h ; Demain midi = 12 h ; Demain soir = 19 h ;
  Autre = champ date et heure. « Ce soir » est désactivé à partir de 18 h 55.
- Pré-rempli : durée 1 h ; type de la boutique ; zone de la dernière vente, sinon zones de la boutique
  (tronquées à 200). Un champ vidé par le vendeur reste vide.
- « Plus d'options » : description (facultative), durée, type, zone, aperçus, couverture (sélecteur de
  fichier natif, qui propose caméra ou galerie), plafond, audio. Une erreur dans ces champs ouvre le bloc.
- Règles : `AssistedSaleForm` **hérite** de `FlashSaleForm` ; il traduit « Quand ? » en `start_time`, puis les
  contrôles existants s'appliquent (3 par jour, chevauchement, 2 h, quota). Les refus s'affichent sous « Quand ? ».
- Titre : 32 caractères au plus sur cet écran ; vide = première proposition. Un titre repris plus long et non
  modifié est accepté. Doublons entre boutiques autorisés (le slug reste unique).
- Après « Publier » : vente neuve → `products:create` ; vente refaite → page de détail (produits déjà là).

### 3.2 Refaire ma dernière vente
- Source : la vente non annulée la plus récemment créée de la boutique. Même écran, pré-rempli (`?refaire=1`).
- Reprend : titre, description manuelle, zone, type, plafond, durée, aperçus, couverture, audio, produits liés
  actifs avec prix promo et ordre. Ne reprend ni date, ni commandes, ni inscrits.
- Si l'ancien titre était une proposition automatique, la proposition du nouveau créneau le remplace.
- Si l'ancienne description était automatique, elle est recalculée.

### 3.3 La description suit les produits
- Migration **additive** `flash_sales.0017` : `FlashSale.description_auto` (booléen, `default=False`,
  `db_default=False`). Les ventes existantes restent à faux : jamais réécrites.
- Devient vrai : création par le nouvel écran avec description vide.
- Devient faux : le vendeur (ou l'admin) modifie le texte. L'écran de modification envoie le texte affiché
  à l'ouverture (`description_initial`) : un produit ajouté entre-temps ne compte pas comme une modification.
  Description vidée = retour à l'automatique.
- Recalcul (après validation de la transaction) : lien produit-vente ajouté, modifié ou retiré ; produit
  modifié (prix, actif) ou supprimé ; zone modifiée. Pas sur un simple mouvement de stock.
- Seulement si la vente est `SCHEDULED` ou `LIVE` et non finie : une vente passée n'est jamais réécrite.
- Comptent les produits actifs liés et actifs, au prix de la vente, même à stock nul.
- Un échec du recalcul est journalisé et ne fait **jamais** échouer l'action produit ou la commande.

### 3.4 Interrupteur et retour arrière
- `HAYAFLASH_ASSISTED_SALE` (env), **faux par défaut**. Faux : écran actuel, aucun recalcul, aucune description
  automatique créée. Les textes déjà générés restent tels quels.
- Retour arrière : passer à `false` et recréer `web`. Retour du code sans retour de migration possible
  grâce à `db_default`. La correction des teasers n'est pas sous interrupteur.

## 4. Phrases à relire

### 4.1 Titres (proposition 1 = pré-choisie ; `{jour}` / `{Jour}` = lundi … dimanche)

**Mode**
- Ce soir : « La mode de ce soir » · « Mode : vente ce soir » · « Ce soir : la mode »
- Demain midi : « La mode de {jour} midi » · « Mode : vente de {jour} » · « {Jour} midi : la mode »
- Demain soir : « La mode de {jour} soir » · « Mode : vente de {jour} » · « {Jour} soir : la mode »
- Autre : « La mode en vente » · « Notre vente mode » · « À vendre : la mode »

**Chaussures**
- Ce soir : « Les chaussures de ce soir » · « Chaussures : vente ce soir » · « Ce soir : les chaussures »
- Demain midi : « Les chaussures de {jour} midi » · « Chaussures : vente de {jour} » · « {Jour} midi : les chaussures »
- Demain soir : « Les chaussures de {jour} soir » · « Chaussures : vente de {jour} » · « {Jour} soir : les chaussures »
- Autre : « Les chaussures en vente » · « Notre vente chaussures » · « À vendre : les chaussures »

**Beauté**
- Ce soir : « La beauté de ce soir » · « Beauté : vente ce soir » · « Ce soir : la beauté »
- Demain midi : « La beauté de {jour} midi » · « Beauté : vente de {jour} » · « {Jour} midi : la beauté »
- Demain soir : « La beauté de {jour} soir » · « Beauté : vente de {jour} » · « {Jour} soir : la beauté »
- Autre : « La beauté en vente » · « Notre vente beauté » · « À vendre : la beauté »

**Électronique**
- Ce soir : « Les appareils de ce soir » · « Appareils : vente ce soir » · « Ce soir : les appareils »
- Demain midi : « Les appareils de {jour} midi » · « Appareils : vente de {jour} » · « {Jour} midi : les appareils »
- Demain soir : « Les appareils de {jour} soir » · « Appareils : vente de {jour} » · « {Jour} soir : les appareils »
- Autre : « Les appareils en vente » · « Notre vente appareils » · « À vendre : les appareils »

**Alimentation**
- Ce soir : « Les provisions de ce soir » · « Provisions : vente ce soir » · « Ce soir : les provisions »
- Demain midi : « Les provisions de {jour} midi » · « Provisions : vente de {jour} » · « {Jour} midi : les provisions »
- Demain soir : « Les provisions de {jour} soir » · « Provisions : vente de {jour} » · « {Jour} soir : les provisions »
- Autre : « Les provisions en vente » · « Notre vente provisions » · « À vendre : les provisions »

**Maison**
- Ce soir : « La déco maison de ce soir » · « Déco maison : vente ce soir » · « Ce soir : la déco maison »
- Demain midi : « La déco maison de {jour} midi » · « Déco maison : vente de {jour} » · « {Jour} midi : la déco maison »
- Demain soir : « La déco maison de {jour} soir » · « Déco maison : vente de {jour} » · « {Jour} soir : la déco maison »
- Autre : « La déco maison en vente » · « Notre vente déco maison » · « À vendre : la déco maison »

**Autre ou type vide**
- Ce soir : « Les articles de ce soir » · « Articles : vente ce soir » · « Ce soir : les articles »
- Demain midi : « Les articles de {jour} midi » · « Articles : vente de {jour} » · « {Jour} midi : les articles »
- Demain soir : « Les articles de {jour} soir » · « Articles : vente de {jour} » · « {Jour} soir : les articles »
- Autre : « Les articles en vente » · « Notre vente articles » · « À vendre : les articles »

Toutes font 32 caractères au plus (vérifié par test).

### 4.2 Description (assemblée dans cet ordre, séparée par une espace)

| Cas | Phrase |
|---|---|
| 1 produit | « 1 article à {prix} F. » |
| Plusieurs, même prix | « {n} articles à {prix} F. » |
| Plusieurs, prix différents | « {n} articles à partir de {prix} F. » |
| Prix barré : l'unique produit | « En promo. » |
| Prix barré : tous | « Tous en promo. » |
| Prix barré : 1 parmi plusieurs | « 1 article en promo. » |
| Prix barré : {k} parmi {n} | « {k} articles en promo. » |
| Zone renseignée | « Livraison à {zone}. » |
| Aucun produit | la seule phrase de livraison, ou rien |

« Promo » uniquement si un prix barré est réellement affiché (`promo_discount`, donc jamais si
`HAYAFLASH_PROMO_DISPLAY=false`). Jamais « stock limité » ni « nouveauté ». Prix écrits « 5 000 F ».

### 4.3 Textes de l'écran
« Refaire ma dernière vente » · « Mêmes produits, mêmes réglages. Choisis seulement quand. » · « Quand ? » ·
« Ce soir, 19 h » · « Demain midi, 12 h » · « Demain soir, 19 h » · « Autre » · « Titre » ·
« Autres idées » · « Plus d'options » · « Description (facultative) » ·
« Laisse vide : elle s'écrit toute seule avec tes produits. » · « Publier » ·
Messages : « Choisis quand vendre. » · « Ce soir est passé : choisis un autre moment. » ·
« Vente publiée. Ajoute tes produits. » · « Vente publiée avec les mêmes produits. »

## 5. Questions métier (réponses proposées)

1. Corriger la perte des aperçus (§ 2.1) dans ce lot ? Proposé : oui.
2. « La mode » / « article » à la place de « sacs » (§ 2.2) convient-il ? Sinon il faut un champ de plus (hors lot).
3. Heures 12 h et 19 h, et « Ce soir » désactivé à 18 h 55 : d'accord ?
4. « Habitué » = au moins une vente non annulée : d'accord ?
5. Après publication : ajout un par un (`products:create`, proposé) ou Publication rapide (qui montre le
   catalogue grossiste aux revendeuses) ?
6. « Refaire » reprend aussi le plafond, l'audio et les produits épuisés (stock 0) : d'accord ? Proposé : oui.
7. Description vidée à la modification = de nouveau automatique : d'accord ?
8. Interrupteur faux par défaut : d'accord ?
9. « Livraison à {zone}. » reprend la saisie telle quelle (« Livraison à Tout Bamako. » possible). Proposé : accepter.
10. « La déco maison » pour le type Maison : d'accord ?

## 6. Réponses validées par Alex (26/12) — font foi sur les § 3 à 5

Questions 1, 2 et 4 à 10 : propositions acceptées. Question 3 **remplacée** : les créneaux 12 h / 19 h et la
désactivation à 18 h 55 sont abandonnés.

### 6.1 Plages du marché
- Réglables dans l'admin, sans redéployer. Au départ : **9 h – 12 h** et **17 h – 00 h** (heure de Bamako).
  « 00 h » comme fin signifie minuit à la fin de la journée.
- Dans une plage, l'heure de début est libre ; la vente tient **entièrement** dans la plage ; durée 2 h au plus.
- Règle appliquée à toutes les boutiques (formulaire actuel, vente assistée, saisie par l'équipe, admin),
  à la création et quand les horaires d'une vente sont modifiés.
- Les ventes déjà programmées ne changent pas : ni à l'ouverture automatique, ni en modifiant autre chose
  que leurs horaires.
- Interrupteur `HAYAFLASH_MARKET_WINDOWS_ENABLED`, **coupé par défaut** (aucune restriction). Retour arrière :
  le couper.
- Table vide : les deux plages de départ servent de valeurs (pas de migration de données).
- Refus : « Le marché est ouvert de 9 h à 12 h et de 17 h à 00 h. La vente doit tenir dans une de ces
  plages. » (horaires lus dans la configuration).

### 6.2 Boutons « Quand ? »
- Les prochains débuts de plage (« Aujourd'hui 17 h », « Demain 9 h », « Demain 17 h ») puis « Autre ».
  Ils suivent les plages de l'admin, interrupteur coupé ou non. Aucun n'est choisi d'avance.
- Titres selon le moment : début avant 12 h « … de ce matin » / « … de {jour} matin » ; à partir de 17 h
  « … de ce soir » / « … de {jour} soir » ; sinon « … d'aujourd'hui » / « … de {jour} ».

### 6.3 Textes ajoutés au développement (à relire)

Titres « de ce matin » et « d'aujourd'hui » (la première proposition est la pré-choisie). Les titres du soir
sont ceux de la colonne « Ce soir » / « Demain soir » du § 4.1 ; « Autre » garde sa colonne. Les phrases « midi »
du § 4.1 ne servent plus.

**Mode**
- Ce matin : « La mode de ce matin » · « Mode : vente ce matin » · « Ce matin : la mode »
- Matin d'un autre jour : « La mode de {jour} matin » · « Mode : vente de {jour} » · « {Jour} matin : la mode »
- Aujourd'hui (12 h – 17 h) : « La mode d'aujourd'hui » · « Mode : vente aujourd'hui » · « Aujourd'hui : la mode »
- Autre jour (12 h – 17 h) : « La mode de {jour} » · « Mode : vente de {jour} » · « {Jour} : la mode »

**Chaussures**
- Ce matin : « Les chaussures de ce matin » · « Chaussures : vente ce matin » · « Ce matin : les chaussures »
- Matin d'un autre jour : « Les chaussures de {jour} matin » · « Chaussures : vente de {jour} » · « {Jour} matin : les chaussures »
- Aujourd'hui (12 h – 17 h) : « Les chaussures d'aujourd'hui » · « Chaussures : vente aujourd'hui » · « Aujourd'hui : les chaussures »
- Autre jour (12 h – 17 h) : « Les chaussures de {jour} » · « Chaussures : vente de {jour} » · « {Jour} : les chaussures »

**Beauté**
- Ce matin : « La beauté de ce matin » · « Beauté : vente ce matin » · « Ce matin : la beauté »
- Matin d'un autre jour : « La beauté de {jour} matin » · « Beauté : vente de {jour} » · « {Jour} matin : la beauté »
- Aujourd'hui (12 h – 17 h) : « La beauté d'aujourd'hui » · « Beauté : vente aujourd'hui » · « Aujourd'hui : la beauté »
- Autre jour (12 h – 17 h) : « La beauté de {jour} » · « Beauté : vente de {jour} » · « {Jour} : la beauté »

**Électronique**
- Ce matin : « Les appareils de ce matin » · « Appareils : vente ce matin » · « Ce matin : les appareils »
- Matin d'un autre jour : « Les appareils de {jour} matin » · « Appareils : vente de {jour} » · « {Jour} matin : les appareils »
- Aujourd'hui (12 h – 17 h) : « Les appareils d'aujourd'hui » · « Appareils : vente aujourd'hui » · « Aujourd'hui : les appareils »
- Autre jour (12 h – 17 h) : « Les appareils de {jour} » · « Appareils : vente de {jour} » · « {Jour} : les appareils »

**Alimentation**
- Ce matin : « Les provisions de ce matin » · « Provisions : vente ce matin » · « Ce matin : les provisions »
- Matin d'un autre jour : « Les provisions de {jour} matin » · « Provisions : vente de {jour} » · « {Jour} matin : les provisions »
- Aujourd'hui (12 h – 17 h) : « Les provisions d'aujourd'hui » · « Provisions : vente aujourd'hui » · « Aujourd'hui : les provisions »
- Autre jour (12 h – 17 h) : « Les provisions de {jour} » · « Provisions : vente de {jour} » · « {Jour} : les provisions »

**Maison**
- Ce matin : « La déco maison de ce matin » · « Déco maison : vente ce matin » · « Ce matin : la déco maison »
- Matin d'un autre jour : « La déco maison de {jour} matin » · « Déco maison : vente de {jour} » · « {Jour} matin : la déco maison »
- Aujourd'hui (12 h – 17 h) : « La déco maison d'aujourd'hui » · « Déco maison : vente aujourd'hui » · « Aujourd'hui : la déco maison »
- Autre jour (12 h – 17 h) : « La déco maison de {jour} » · « Déco maison : vente de {jour} » · « {Jour} : la déco maison »

**Autre ou type vide**
- Ce matin : « Les articles de ce matin » · « Articles : vente ce matin » · « Ce matin : les articles »
- Matin d'un autre jour : « Les articles de {jour} matin » · « Articles : vente de {jour} » · « {Jour} matin : les articles »
- Aujourd'hui (12 h – 17 h) : « Les articles d'aujourd'hui » · « Articles : vente aujourd'hui » · « Aujourd'hui : les articles »
- Autre jour (12 h – 17 h) : « Les articles de {jour} » · « Articles : vente de {jour} » · « {Jour} : les articles »

Boutons : « Aujourd'hui {heure} », « Demain {heure} », « {Jour} {heure} » (ex. « Samedi 9 h »), « Autre ».

Autres textes :
- « Ce moment est passé : choisis un autre moment. » (remplace « Ce soir est passé… »).
- « Supprimer » (bouton qui retire l'enregistrement audio).
- Admin : « Plage d'ouverture du marché », « Plages d'ouverture du marché », « Ouverture », « Fermeture »,
  « 00:00 = minuit, à la fin de la journée. », « Active », « La fermeture doit être après l'ouverture (00:00 = minuit). ».

## 7. Ajustements d'Alex (26/12, arrêt 2) — font foi sur les § 3 à 6

Objectif : une vendeuse peu ou pas lettrée publie sans rien lire de long ni rien écrire. Tout ce qui suit
reste sous `HAYAFLASH_ASSISTED_SALE` (coupé) : rien ne change tant que l'interrupteur est coupé.
Les propositions des § 7.7 et 7.8 sont validées et codées.

### 7.1 Titre
- Un seul titre affiché, pré-choisi ; les 2 autres restent cachés tant qu'on n'a pas touché « Autres idées ».
- Jamais « demain » dans un titre : le jour (« La mode de dimanche soir »).
- Soir = 17 h à 4 h 59. De 0 h à 4 h 59, la vente appartient au soir de la veille (jour du titre et « ce soir »).
  Matin = 5 h à 11 h 59 ; journée = 12 h à 16 h 59. Les limites journalières de ventes ne changent pas.

### 7.2 Description (déjà en place, à verrouiller par des tests)
Automatique ; recalculée à chaque ajout, retrait ou changement de prix ; produits actifs seulement ; un texte
écrit par la vendeuse n'est jamais écrasé ; champ dans « Plus d'options ».

### 7.3 Refaire ma dernière vente
- Bouton principal en haut, avec les photos des produits.
- Titre toujours recréé pour la nouvelle date ; description automatique recréée.
- Produits épuisés (stock disponible 0) signalés avant de publier, sans bloquer.

### 7.4 Quand ?
- Boutons « Ce soir 20 h », « Demain 9 h », « Demain 20 h », « Autre heure » ; jamais une heure passée
  (« Ce soir 20 h » masqué à partir de 20 h). Aucun n'est choisi d'avance.

### 7.5 Écran
Grands boutons avec icônes, le moins de texte possible. « Description (pas obligatoire) ».
« Publier ma vente ». « Cette heure est passée. Choisis une autre heure. » (aussi pour « Autre heure »).

### 7.6 Sécurité
Tant qu'aucun produit n'est ajouté : « Ajouter mes produits » en grand, et ni lien de partage ni QR code.

### 7.7 Conflits avec l'existant (propositions, validées par Alex le 26/12)
1. **Heures des boutons** : le § 6.2 les tirait des plages de l'admin (9 h, 17 h). Proposition : ajouter à
   chaque plage une « heure proposée » réglable (9 h et 20 h au départ) ; le bouton est masqué si elle est
   passée ou hors plage. Une migration additive.
2. **Refaire** : la tâche T9 gardait un titre saisi à la main ; il sera désormais remplacé. Une description
   écrite à la main reste recopiée.
3. **Ouvrir une vente vide** : « Ouvrir la vente » reste proposé sans produit. Proposition : le masquer tant
   qu'il n'y a pas de produit.
4. **Plages** : au réglage de départ (17 h – 00 h), la règle 0 h – 4 h 59 ne sert que plages coupées ou élargies.
5. **Bouton « Maintenant » à la création** (non ajouté) : la création refuse un début passé et la vente serait
   en direct sans produit. Proposition : garder le bouton existant après l'ajout des produits, renommé
   « Commencer maintenant » ; mêmes règles (quota, 3 par jour, chevauchement, plages).

6. **Vente sans produit visible du public** : le Marché liste les ventes par l'heure, sans vérifier qu'elles
   ont un produit (`analytics/services/market.py`). Ne pas proposer le partage ne la masque pas. Proposition :
   ne pas la lister tant qu'elle est vide (interrupteur activé).

### 7.8 Grille des plages dans l'admin (proposition, validée par Alex le 26/12)

Raison : donner à toutes les boutiques et à toutes les clientes le même rendez-vous, et garder les heures
fermées pour les livraisons. À terme, le marché pourra être libre 24 h/24.

| Ouverture | Fermeture | Heure proposée | Lun | Mar | Mer | Jeu | Ven | Sam | Dim | Active |
|---|---|---|---|---|---|---|---|---|---|---|
| 09:00 | 12:00 | 09:00 | oui | oui | oui | oui | oui | oui | oui | oui |
| 17:00 | 00:00 | 20:00 | oui | oui | oui | oui | oui | oui | oui | oui |

- Une ligne par plage, modifiable directement dans la liste ; autant de lignes que voulu.
- « Heure proposée » alimente les boutons « Quand ? » (les 3 prochaines, puis « Autre heure »).
- Une plage ne passe pas minuit : de 22 h à 2 h = deux lignes.
- Une case « Marché libre 24 h/24 » dans l'admin : cochée, aucune plage n'est imposée. La variable
  `HAYAFLASH_MARKET_WINDOWS_ENABLED` reste le coupe-circuit technique, réglé une fois au déploiement.
- Changer la grille ne modifie jamais une vente déjà programmée.

## 8. Précisions de développement des § 7 (à relire)

### 8.1 Textes affichés non dictés par le § 7
- « Refaire » : « Épuisé » (sur la photo) ; « 1 produit épuisé. » / « 2 produits épuisés. » (au-dessus de « Publier ma vente »).
- Boutons « Quand ? » hors des exemples : « Aujourd'hui {heure} » (matin ou journée du jour), « {Jour} {heure} » ; heure
  proposée avant 5 h : « Ce soir 1 h », « Demain soir 1 h », « {Jour} soir 1 h ».
- Vente sans produit : « Ajoute d'abord tes produits. » (ouverture et QR code refusés) ; « Ajoute tes produits avant de
  prévenir tes inscrits. » (page Réservations, avec le lien « Ajouter mes produits »).
- Confirmation de « Commencer maintenant » : « Commencer la vente maintenant ? ».
- Refus du marché quand aucune plage ne vaut ce jour : « Le marché est fermé ce jour-là. Choisis un autre jour. ».
- Admin : « Heure proposée », « Vide = heure d'ouverture. », « Lun » à « Dim », « Plage », « Ouvrir » (lien de la ligne),
  « Réglage du marché », « Réglages du marché », « Réglage », « Marché », « Marché libre 24 h/24 », « Cochée, aucune
  plage n'est imposée aux ventes. », « L'heure proposée doit être dans la plage. », « Coche au moins un jour, ou décoche
  « Active ». ».
- Retirés : « Mêmes produits, mêmes réglages. Choisis seulement quand. », « Ce moment est passé… ».

### 8.2 Règles précisées
- Grille : aucune migration de données. Quand la grille est vide, l'ouverture de la liste dans l'admin crée les deux
  lignes de départ (elles s'appliquaient déjà).
- Une ligne active sans aucun jour compte comme inactive. Sans ligne active, les valeurs de départ servent. Un jour
  coché sur aucune ligne active est un jour fermé.
- « Marché libre 24 h/24 » lève la règle ; les boutons gardent les heures proposées.
- Vente sans produit actif (interrupteur activé) : absente du Marché, de l'entrée Marché, de la boutique /s/ (en
  cours et à venir), de la « prochaine vente » d'une page terminée et des « autres ventes » après commande ; sa page
  /f/ reste accessible, sans bouton de partage. L'ouverture automatique à l'heure prévue est inchangée.
- « Refaire » : le titre n'est jamais recopié ; la vendeuse peut choisir ou saisir un autre titre (32 caractères).

### 8.3 Corrections après revue
- Libellés des boutons : chacun désigne une seule date. À une semaine ou plus, le quantième est ajouté
  (« Dimanche 3, 20 h », « Lundi 1er, 9 h ») ; après minuit, l'heure de nuit du lendemain se dit « Mardi soir 1 h »
  et non « Ce soir ». Le titre suit la même règle.
- « Refaire » part de la dernière vente non annulée **qui a un produit actif** (remplace le § 3.2) ; sinon il n'est pas
  proposé. La zone pré-remplie vient toujours de la dernière vente.
- Grille : « au moins un jour » ne vaut que pour une ligne active ; l'heure proposée (ou l'ouverture si elle est
  vide) est à 15 minutes au moins de la fermeture. Nouveau texte : « L'heure proposée doit être au moins 15 minutes
  avant la fermeture. ».
- Plan du site et liste de l'API : ventes vides absentes (interrupteur activé).
- Admin : passage à « En cours » refusé sans produit actif. Nouveau texte : « Impossible de mettre en cours une vente
  sans produit actif. ».
