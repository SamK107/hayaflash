# Œil « afficher le mot de passe »

Approuvé par Alex le 01/01/2027.

## Besoin
Voir ce qu'on tape sur un téléphone, au lieu de tout reprendre après une faute.

## Choix
- **Retenu : un œil dans chaque champ.** Geste connu, n'allonge pas le formulaire.
- Écarté : une case sous le champ (souvent cachée par le clavier).

## Comportement
- Masqué par défaut ; un appui affiche, un second masque.
- Un œil par champ ; tous remasqués à l'envoi du formulaire.
- Écrans : connexion, inscription (2 champs), changement de mot de passe (3),
  numéro de paiement (1).
- `autocomplete` inchangé partout, dont `new-password` du numéro de paiement (F-239).
- Aucun changement côté serveur. Sans JavaScript, pas d'œil et le champ marche.

## Technique
Attribut `data-hf-password` sur le champ ; `static/js/hf-base.js` ajoute le bouton
(aucun script inline, CSP). Styles posés par le script : pas de reconstruction Tailwind.
L'œil natif d'Edge (`::-ms-reveal`) est masqué dans `base.html` pour éviter d'en voir deux.
