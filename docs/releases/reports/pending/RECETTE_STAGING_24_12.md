# Recette staging du 24/12/2026 (`a50134d`)

| Contrôle | Résultat | Preuve |
|---|---|---|
| Déploiement, migrations, `/health/`, smoke 6/6, `rembg` absent | réussi | sorties VPS du mainteneur |
| Test 11 : vente programmée ouverte seule | réussi | `auto_open_scheduled_sales : 1 vente(s) ouvertes`, 10:45:35 |
| Test 12 : stock modifié pendant une commande (deux appareils) | réussi | refus « il en reste 1 », puis hausse acceptée après rechargement |
| Commande, confirmation cliente, « Livré et payé » | réussi | commande 1864, 40 000 FCFA encaissés |
| Relance WhatsApp : lien cliquable en entier | réussi | commande 1865 |
| Installation de l'application (HTTPS) | réussi | icône et écran d'ouverture sur Android |
| Fermeture automatique | réussi | `auto_close_live_sales : 1 vente(s) fermees`, 12:45:39 |
| Message vocal d'adresse et position GPS | réussi | commande 1866, vente 116 : vocal de 11 s écouté côté boutique, carte ouverte ; précision annoncée ~2000 m (F-234) |
| Inscription « être alertée » et réservation côté boutique | réussi | réservation reçue à 13:28 |
| « Prévenir » : message WhatsApp prérempli envoyé et reçu | réussi | vente « TEST GPS PLUS », 14:14 ; « Marquer comme prévenu » non testé |
| Partage de l'image, réseau mobile, numéro de paiement | **non testés** | |

## Corrections déployées le soir (`df09bf9` puis `62b9362`)

| Contrôle | Résultat | Preuve |
|---|---|---|
| GPS imprécis annoncé à la boutique (F-234) | réussi | livraison de la commande 1866 |
| Compteur « En cours de livraison » (F-231) | réussi | la case à 52 a disparu du Marché |
| Image du lien partagé (F-235) | réussi après un second correctif (affiche PNG de 2 Mo refusée par WhatsApp) | aperçu WhatsApp avec l'affiche, `?v=5` |
| `/health/` public après déploiement | 200 | `curl` sur le VPS |

## Tests du 25/12

| Contrôle | Résultat | Preuve |
|---|---|---|
| « Marquer comme prévenu » | réussi (la marque est perdue après une nouvelle inscription, F-240) | ligne grisée « Prévenu le 25/12 à 06:28 » |
| Numéro de paiement | enregistré et aperçu affiché ; **non vérifié sur la page de vente** (F-237, F-239) | captures du mainteneur |
| Commande en données mobiles | **non concluant** : « Aucune connexion Internet » à l'écran, bouton sans réaction visible (F-238) | captures du mainteneur |

Constats : F-229 à F-236 ; récidive de F-169 (vhost) corrigée.

## Staging `01defed` (25/12, 17 h 30)

| Contrôle | Résultat |
|---|---|
| Formulaire du numéro de paiement sur PC | réussi : cases vides |
| « Commander » sans réseau | réussi : « Connexion impossible » au-dessus du bouton |
| Numéro sous « Commander · prix » | réussi : affiché sous le bouton après enregistrement (25/12, 17 h 58) |

## État au 25/12 au soir

| Contrôle | Validé ? | Preuve |
|---|---|---|
| « Marquer comme prévenu » | oui | ligne grisée « Prévenu le 25/12 à 06:28 » (capture du mainteneur) ; marque perdue si la personne se réinscrit (F-240) |
| Commande en données mobiles (Wi-Fi coupé) | oui (21 h 19) | commande n° 1868 passée en 4G avec de la data ; les échecs de 18:42 et 19:14 venaient d'un forfait à zéro (F-246) |
| Vente mêlant deux grossistes et la boutique | test automatisé seulement | **non essayée à la main sur le staging** (F-245) |
