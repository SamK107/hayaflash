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
| T8 Écran mobile | à faire |
| T9 Refaire ma dernière vente | à faire |
| T10 Fin de lot | à faire |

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
