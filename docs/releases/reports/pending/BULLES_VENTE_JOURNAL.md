# Messages flottants de la page de vente (28/12)

Demandes d'Alex, qui remplacent la pile animée du fil de vente (chantier B de SPEC_06).
Refusés : une bulle dans une ligne réservée, puis des pastilles blanches à montée lente.
Version retenue pour essai, inspirée du direct TikTok (retour d'Alex sur vidéo) :

- trois messages sans fond, sur deux lignes, gris-bleu, halo blanc, espacés de 10 px,
  à 56 px du bas, éclair HayaFlash ;
- ils surgissent à 0,6 s d'intervalle en poussant les précédents, restent, puis montent
  ensemble et s'effacent ; ensuite 7,5 s d'écran libre ;
- les nouveautés passent d'abord et reviennent une fois au plus ; la salve est complétée
  par des faits en cours de la vente (disponible, promo, couleurs, stock), jamais inventés ;
- commandes d'un même article regroupées (« 4 commandes · Sac wax ») ;
- `pointer-events: none`, masqué pendant la commande, sans mouvement si animations réduites ;
- commandes des 10 dernières minutes (produit et ancienneté, identifiant haché, rien sur
  l'acheteuse), stock bas, prix promo, nouvel article ; « Bienvenue » une fois, sans numéro ;
- « Ferme dans » collé en haut ; stock des cartes tenu à jour par `hf-live-pulse.js`.

Vérification dans un navigateur : `python scripts/captures_fil_vente.py` (Chromium requis).
Connu : pendant les 6 s d'une salve, un message passe devant un nom ou un prix ; non essayé sur un
téléphone modeste réel.
