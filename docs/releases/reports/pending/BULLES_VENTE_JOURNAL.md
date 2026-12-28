# Messages flottants de la page de vente (28/12)

Demandes d'Alex, qui remplacent la pile animée du fil de vente (chantier B de SPEC_06).
Refusés : une bulle dans une ligne réservée, puis des pastilles blanches à montée lente.
Version retenue pour essai, inspirée du direct TikTok :

- une petite ligne sans fond (éclair HayaFlash, texte foncé, halo blanc) ;
- une nouvelle ligne surgit et pousse les autres (0,28 s), 3 au plus ;
- salve de 5 s, puis au moins 10 s d'écran libre ; rien à signaler, rien ;
- chaque événement revient une fois au plus, seulement s'il est toujours vrai ;
- commandes d'un même article regroupées (« 4 commandes · Sac wax ») ;
- `pointer-events: none`, masqué pendant la commande, sans mouvement si animations réduites ;
- commandes des 10 dernières minutes (produit et ancienneté, identifiant haché, rien sur
  l'acheteuse), stock bas, prix promo, nouvel article ; « Bienvenue » une fois, sans numéro ;
- « Ferme dans » collé en haut ; stock des cartes tenu à jour par `hf-live-pulse.js`.

Vérification dans un navigateur : `python scripts/captures_fil_vente.py` (Chromium requis).
Connu : pendant les 5 s, un message peut passer devant un nom ou un prix ; non essayé sur un
téléphone modeste réel.
