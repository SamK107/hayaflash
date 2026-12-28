# Bulles de la page de vente (28/12)

Demandes d'Alex, qui remplacent la pile animée du fil de vente (chantier B de SPEC_06).
Première version (une bulle dans une ligne réservée) refusée : garder l'effet flottant
façon live, amélioré.

- Bulles en bas à gauche (54 % de la largeur, 240 px au plus), montée lente en CSS, fondu
  et léger flou en fin de course, 3 au plus, une toutes les 5 s au plus.
- `pointer-events: none` sur tout le bloc ; toucher réel vérifié par
  `scripts/captures_fil_vente.py` (hors pytest, il demande Chromium).
- Masquées pendant la commande (`hf-order-entry`, émis par le tiroir) et dès qu'un champ
  a le focus.
- Vrais événements seulement : commandes non annulées des 10 dernières minutes (nom du
  produit et ancienneté, identifiant haché, rien sur l'acheteuse), puis stock bas, prix
  promo et nouvel article apparus pendant la visite. « Bienvenue » une fois par session et
  par boutique, sans numéro (le numéro masqué est retiré).
- Animations réduites : une seule bulle fixe.
- « Ferme dans » reste collé en haut avec l'en-tête ; le stock des cartes reste tenu à
  jour par `hf-live-pulse.js`.
- Connu : les bulles passent par moments devant un nom ou un prix (effet demandé) ;
  plusieurs commandes du même produit donnent des bulles identiques.
