# Lot D : écrans simples pour vendeurs peu lettrés (SPEC)

Branche `task/ecrans-simples`, mobile d'abord. Source : `Claude outputs/PROMPT_MACRO_HayaFlash.md`, « Lot D ». Plan : `LOT_D_PLAN.md`.
Règle : une photo, un prix, un gros bouton ; le reste pré-rempli ou caché (jamais supprimé) ; icône et mot court sur chaque bouton.
Décision du 25/12 : pas d'arrêt entre D1 et D4 (comptes rendus sans attente).

## 1. Constats (code lu)

| Sujet | Constat | Référence |
|---|---|---|
| Inscription | Deux champs mot de passe, contrôle d'égalité ; validateurs Django (8 caractères) | `templates/accounts/register.html:75-104`, `core/views.py:91-113,236-237`, `accounts/services/passwords.py:25-34` |
| Code partenaire | Toujours visible, déjà pré-rempli depuis le cookie du lien | `register.html:123-137`, `core/views.py:228-232` |
| Connexion | Aucun « Mot de passe oublié » ; aucun réglage « numéro de l'équipe » | `templates/accounts/login.html:29-70`, `config/settings/base.py` |
| Blocage | 5 échecs = 30 minutes | `config/settings/base.py:589-590` |
| Nouveau produit | Ordre : photos, nom, description, prix, quantité, unité, ordre | `templates/products/product_form.html:98-281`, `products/forms.py:8-59` |
| Création | `create_product` puis `attach_product_to_sale` | `products/views.py:56-84`, `products/services/crud.py:13-108` |
| Publication rapide | Grille photo, nom, prix catalogue, prix promo, stock, ordre ; nouvelle ligne à stock 0 | `templates/products/quick_publish.html:245-350`, `static/js/hf-seller.js:206-224` |
| Commandes | La page ne fait que « Confirmer » / « Annuler » ; les étapes de livraison y sont refusées | `orders/services/dashboard.py` (`advance_order_status`), `templates/orders/partials/order_row.html:70-101` |
| Livraisons | Nom du livreur saisi à la main ; « Livré et payé », « Livré, pas encore payé », « Échec » sans icône | `templates/delivery/partials/delivery_row.html:80-147` |
| Rafraîchissement | Liste des livraisons remplacée toutes les 10 s (une saisie en cours est effacée) | `templates/delivery/deliveries_dashboard.html` (`hx-trigger="load, every 10s"`) |
| Import revendeur | Un champ libre pré-rempli avec le prix minimum ; alerte à confirmer, jamais de blocage | `templates/distrib/reseller_catalog.html:27-39`, `distrib/services/pricing.py:19-39`, `distrib/services/allocation.py:119-121` |
| Boutique suspendue | Écriture refusée par défaut ; lignes en lecture seule | `accounts/middleware.py:28-80`, `orders/services/dashboard.py` (`as_read_only_order_row`), `delivery/services/seller_dashboard.py` (`as_read_only_delivery_row`) |
| CSP | Aucun `<script>` inline ni attribut `on*=` ; Alpine autorisé | `core/tests_csp.py` |

## 2. Prix catalogue et prix promo (à lire avant D2)

- **Prix catalogue** = le prix du produit dans la boutique (`Product.price`, `products/models.py:34-39`). Le même pour toutes les ventes.
- **Prix promo** = le prix de ce produit **dans une vente** (`FlashSaleProduct.promo_price`, `products/models.py:297-304`). Facultatif.
- **La cliente paie** le prix promo s'il existe, sinon le prix catalogue (`effective_price`, `products/models.py:326-329`). Ce montant est figé sur la commande (`orders/services/create_order.py:152,171`).
- **Prix barré** : affiché seulement si le prix promo est plus petit que le prix catalogue (`products/services/crud.py:139-165` ; `/order/` : `orders/services/client_order.py:246-250`). Si `HAYAFLASH_PROMO_DISPLAY` est coupé, rien n'est barré, le prix payé ne change pas.
- La grille envoie `promo_price` par vente (`hf-seller.js:561-577`). Elle ne change pas le prix catalogue d'un produit existant (`products/api.py`, `bulk_update`).

Mode simple proposé : « Prix » = ce que la cliente paie ; « Ancien prix » = ce qui est barré.

| Saisie en mode simple | Enregistré | La cliente paie | Barré |
|---|---|---|---|
| Nouveau, Prix 5000 | catalogue 5000, pas de promo | 5000 | rien |
| Nouveau, Prix 5000, Ancien 7000 | catalogue 7000, promo 5000 | 5000 | 7000 |
| Nouveau, Ancien ≤ Prix | refusé à l'écran | | |
| Existant (catalogue 7000), Prix 5000 | promo 5000 | 5000 | 7000 |
| Existant, Prix = catalogue | promo vide | catalogue | rien |
| Existant, Prix au-dessus du catalogue | promo = prix saisi, catalogue inchangé | prix saisi | rien |

Le calcul du prix facturé n'est pas touché. L'« Ancien prix » d'un produit existant est affiché, non modifiable ici.
Sur une vente en cours, le prix d'un produit déjà en vente reste figé (`products/api.py:597-605`).

## 3. Écarts entre le prompt et le code

1. **« Prix minimum » (D4)** : le code l'appelle « prix conseillé » et ne bloque jamais (décision F-195, `distrib/services/pricing.py:1-6`, suivi de release) ; SPEC_03 §5.3 et le prompt disent « minimum ». Question 1.
2. **D3, « un seul bouton : l'étape suivante »** : confirmer est sur Commandes, envoyer et résultat sur Livraisons (circuit unique testé, `orders/tests_circuit_unique.py`). Question 2.
3. **Publication rapide simple** : le prompt ne cite pas la quantité, mais un produit à stock 0 ne se commande pas. Question 3.
4. **Résultat** : il y a trois résultats ; en mode simple, les trois gros boutons sont affichés ensemble.
5. **« Livré, pas payé »** n'a aucune action ensuite (`_action_flags`) : aucun bouton, inchangé.
6. **Gouvernance** : le prompt demande `CLAUDE.md` à jour ; `MACRO_PLAN.md` le réserve au pilote. Le lot écrit le texte proposé dans son journal.

## 4. Interrupteurs et retour arrière

Quatre réglages, **faux par défaut**, lus par `getattr(settings, NOM, False)` : `HAYAFLASH_SIMPLE_ACCOUNTS` (D1), `HAYAFLASH_SIMPLE_PRODUCT` (D2), `HAYAFLASH_SIMPLE_ORDERS` (D3), `HAYAFLASH_SIMPLE_IMPORT` (D4). Plus `HAYAFLASH_TEAM_WHATSAPP` (chiffres avec indicatif ; vide = lien caché).
Retour arrière : remettre `false` et redémarrer `web`. Aucune migration, aucune donnée à restaurer ; les noms « Moi-même » et les prix saisis restent valides avec les écrans actuels. Interrupteur coupé = écrans actuels inchangés.

## 5. Boutique suspendue

Aucune nouvelle vue d'écriture : `WRITE_ALLOWED_VIEWS` ne change pas. Produit, grille, confirmation, annulation, livraison et `distrib:reseller_import` restent refusés (403). Les nouveaux boutons sont absents des lignes en lecture seule. Connexion et « Mot de passe oublié ? » restent disponibles.

## 6. Comportement attendu et textes affichés (à relire)

### D1 Comptes
- Un seul champ mot de passe avec bouton « Voir » / « Cacher » ; `password2` ignoré par le serveur ; règles inchangées.
- Code partenaire : si le lien l'a rempli, champ visible et rempli ; sinon bouton « J'ai un code » qui ouvre le champ. Champ ouvert aussi après une erreur si un code a été tapé.
- Connexion : « Mot de passe oublié ? » ouvre `wa.me/<numéro équipe>` avec un message prêt. Aucun numéro dans l'URL, aucune réinitialisation automatique.

| Endroit | Texte |
|---|---|
| Bouton œil | « Voir » / « Cacher » |
| Aide mot de passe | « 8 caractères ou plus » |
| Code | « J'ai un code » ; libellé « Code partenaire » |
| Connexion | « Mot de passe oublié ? Écris-nous sur WhatsApp » |
| Message prêt | « Bonjour HayaFlash, j'ai oublié mon mot de passe. » |

Procédure support (ajoutée à `docs/RUNBOOK_JOUR_J.md`) : 1) la demande doit venir du numéro WhatsApp inscrit, sinon refuser ; 2) `/admin/` > Utilisateurs > chercher le numéro > changer le mot de passe (provisoire, 8 caractères ou plus, différent à chaque fois) ; 3) répondre dans la même conversation ; 4) demander de le changer dans « Paramètres ». Les anciennes sessions sont fermées. Après 5 échecs, attendre 30 minutes. Message provisoire proposé : « Voici ton mot de passe provisoire : … Connecte-toi puis change-le dans Paramètres. »

### D2 Produit
**Nouveau produit** (création seulement ; la modification garde l'écran actuel) : photo, prix, quantité (− / +, départ 1), nom proposé « Article N » (N = nombre de produits de la boutique + 1), modifiable, vidé = proposition. « Plus d'options » fermé : description et vocal, unité, ordre ; il s'ouvre si l'un d'eux a une erreur. La photo reste facultative.

**Publication rapide** : mode simple par défaut (photo, prix, « Ancien prix » facultatif, quantité, case « En vente ») ; bouton « Mode avancé » = grille actuelle ; retour par « Mode simple ». Les valeurs sont conservées en passant d'un mode à l'autre. Nouvelle ligne : nom proposé, quantité 1. Le mode support (équipe) reste en mode avancé.

| Endroit | Texte |
|---|---|
| Champs | « Photo », « Prix (FCFA) », « Quantité », « Nom » |
| Boutons | « − », « + » (libellés lus : « Enlever 1 », « Ajouter 1 ») ; « Plus d'options » ; « Ajouter le produit » |
| Grille | « Prix », « Ancien prix (facultatif) », « Quantité », « En vente », « Nouveau produit », « Publier » |
| Modes | « Mode avancé », « Mode simple » |
| Erreur | « L'ancien prix doit être plus grand que le prix. » |
| Aide | « L'ancien prix sera barré. La cliente paie le prix. » |

### D3 Commandes
Statuts, stock et services inchangés. Un seul bouton principal par carte ; « Annuler » reste, en petit, là où il existe déjà.

| Carte Commandes | Bouton principal (icône) |
|---|---|
| En attente | « Confirmer » (check) |
| À livrer | « Envoyer en livraison » (truck), mène à la carte Livraison |
| En livraison | « Donner le résultat » (flag), mène à la carte Livraison |
| Livré, échec, annulé, boutique suspendue | aucun (le lien actuel « Gérer la livraison → » reste en lecture seule) |

Carte Livraison, avant le départ : titre « Qui livre ? » ; boutons « Moi-même » (user), puis 4 noms au plus déjà saisis par la boutique (les plus récents, sans doublon de casse) ; « Autre nom » ouvre le champ « Nom du livreur » + « Envoyer ». Un toucher = départ. « Échec » reste en petit.
En livraison : trois gros boutons « Livré et payé » (vert, check-circle), « Livré, pas payé » (ambre, clock), « Échec » (rouge, x-circle).
Le rafraîchissement automatique est suspendu pendant la saisie d'un nom.

### D4 Revendeur
Sur chaque article non importé : boutons « +500 », « +1 000 », « +1 500 » au-dessus du prix de gros ; un toucher remplit le prix (sans envoyer) et affiche « Vous gagnez … F » (prix − prix de gros), aussi en saisie libre. Prix sous le gros : « Vous perdez … F ». Bouton d'envoi « Ajouter à ma boutique ». Champ libre « Autre prix (FCFA) ». Défaut inchangé : prix minimum.
Selon la question 1 (option retenue dans le plan : bloquer quand l'interrupteur est actif) : bouton sous le minimum grisé avec « Sous le minimum » ; le serveur refuse : « Prix trop bas : minimum … FCFA. » Limite : le blocage ne porte que sur l'import ; un prix promo posé ensuite reste traité par l'alerte actuelle (F-195).

## 7. Questions métier

1. **D4** : sous le prix minimum, faut-il **bloquer** à l'import (prompt) ou garder **alerte + confirmation** (décision F-195) ? Recommandation : suivre le prompt, à l'import seulement, mode simple.
2. **D3** : un bouton sur Commandes qui mène à la carte Livraison (recommandé, services et circuit inchangés), ou faire partir la livraison directement depuis Commandes ?
3. **D2** : garder la quantité (départ 1) dans la Publication rapide simple ? Recommandation : oui.
4. **D2** : nom proposé « Article N » convient-il (plutôt que « Chaussures N ») ?
5. **D1** : quel numéro WhatsApp de l'équipe mettre dans `HAYAFLASH_TEAM_WHATSAPP` (nécessaire avant activation, pas avant le code) ?

## 8. Réponses validées par Alex (26/12) — font foi sur les § 6 et 7

(1) Sous le prix minimum : bloquer à l'import, mode simple. (2) Le bouton principal d'une commande mène à la
carte Livraison, circuit inchangé. (3) Quantité conservée (départ 1) en Publication rapide simple. (4) Nom
proposé « Article N ». (5) Numéro WhatsApp de l'équipe : **pas encore donné** ; nécessaire avant activation.
