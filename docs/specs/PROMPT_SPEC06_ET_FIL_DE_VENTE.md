# Prompt Claude Code — Deux chantiers en parallèle : SPEC_06 (A) et Fil de vente animé (B)

> Avant de lancer : vérifier la section « Décisions retenues » ci-dessous (D1 à D5 de SPEC_06). Les valeurs indiquées sont les propositions de la spec ; les modifier ici si besoin.

---

```
Tu exécutes UNE tâche composée de deux chantiers HayaFlash indépendants, menés par deux
sous-agents en parallèle, chacun sur sa branche et son worktree. Méthode Superpowers :
using-git-worktrees, dispatching-parallel-agents / subagent-driven-development, TDD,
verification-before-completion, finishing-a-development-branch. Règles de CLAUDE.md
(section « Règles SDD ») et de docs/EXECUTION_V2.md. Ruff exactement comme la CI :
ruff check . --select E,F,W --ignore E501. Aucune question pendant la tâche, sauf règle
d'arrêt a à g de docs/EXECUTION_V2.md.

== CHANTIER A — SPEC_06 (confirmation cliente, boutiques maison, numéro de paiement) ==
Spécification : docs/specs/SPEC_06_CONFIRMATION_CLIENTE_NUMEROS.md (+ SPEC_04, SPEC_03).
Branche : task/spec06-confirmation   Worktree : ../hayaflash-spec06

Ordre interne obligatoire :
A.1 Audits A1, A2, A3 sans modifier le code. Rapport :
    docs/releases/reports/pending/AUDIT_SPEC06.md (fichiers, lignes, risques).
A.2 Implémentation F1, F2, F3 selon la spec et les décisions ci-dessous.
    Règle conditionnelle : si l'audit A1 montre qu'une boutique affiliée Distrib expose son
    propre numéro quelque part côté cliente, NE PAS activer les numéros fictifs (F2.3) :
    corriger d'abord l'exposition, le noter dans le rapport, et laisser F2.3 désactivé.
    Si A3 montre que des éléments de SPEC_04 nécessaires à F1 manquent, implémenter F1 sans
    eux (aucune réimplémentation de SPEC_04) et le signaler.

Décisions retenues (SPEC_06 § 9) :
- D1 : annulation par la cliente ou délai dépassé ne comptent PAS dans le blocage 3/30 j.
- D2 : délai de confirmation 2 h, réglable par l'admin.
- D3 : numéro de paiement figé sur la commande (payment_phone_snapshot).
- D4 : pas d'annulation automatique à échéance (drapeau CLIENT_CONFIRMATION_AUTO_CANCEL faux).
- D5 : numéros fictifs pour les boutiques maison, seulement si A1 est concluant.
Migrations additives uniquement, pas de RunPython lourd. Drapeaux faux par défaut.

== CHANTIER B — Fil de vente animé sur la page publique d'une boutique en vente LIVE ==
Branche : task/fil-de-vente   Worktree : ../hayaflash-fil-vente
Spécification (complète, à respecter telle quelle) :
- Zone fixe en bas à gauche ; messages qui montent lentement et s'effacent en fondu flou vers
  le haut (style commentaires live TikTok) ; pointer-events:none ; au-dessus de toute barre fixe
  du bas ; prefers-reduced-motion respecté ; pause quand l'onglet est caché.
- Messages 100 % réels : produits et couleurs disponibles ; « Plus que N en stock » si stock ≤ 3 ;
  prix promo ; total agrégé des commandes si ≥ 3 ; « Il te reste X min pour commander »
  (calculé depuis end_time). INTERDIT : faux compteurs, identité d'autres acheteuses.
- Endpoint public en lecture seule, cache 10–15 s, rafraîchi toutes les 20 s (HTMX/fetch).
  Rotation côté client (Alpine.js).
- Toast de bienvenue une fois par session et par boutique : « Bienvenue 76******87… »
  seulement si la cliente est déjà identifiable par un mécanisme existant (n'en créer aucun),
  sinon « Bienvenue chez <boutique> ».
- Aucune migration, aucune modification du pipeline de commandes.
- Tests + captures Playwright 360 px et desktop.
- Fichiers probables : template public boutique/vente, static/js/hf-public.js (ou un nouveau
  fichier JS dédié), nouvelle vue + URL dans flash_sales, tests.
- Cohérence avec A : le fil ne doit afficher aucun numéro de téléphone (ni boutique, ni
  grossiste, ni cliente au-delà du masque du toast).

== ÉTAPE 0 — Analyse des fichiers (avant tout code, avant les worktrees) ==
1. Pour chaque chantier, lister les fichiers qui seront créés ou modifiés (templates, JS,
   vues, URL, modèles, migrations, settings, tests).
2. Croiser les deux listes. Points de contact probables à vérifier : template public de la
   vente/boutique (B y ajoute le fil ; A y modifie l'affichage du numéro de paiement sous
   « Commandé » et peut toucher la page de commande réussie), flash_sales/urls.py, fichiers JS
   publics, base.html, settings (drapeaux).
3. S'il y a un ou plusieurs fichiers communs : les nommer dans le journal, et exécuter EN
   SÉQUENCE les parties qui les touchent. Règle : B les modifie en premier (B est le plus petit) ;
   A n'y touche qu'après la fusion de B dans main, en rebasant sa branche sur main. Tout le
   reste des deux chantiers avance en parallèle.
4. Écrire cette analyse dans docs/releases/reports/pending/JOURNAL_SPEC06_FIL.md.

== ÉTAPE 1 — Exécution parallèle ==
- Créer les deux worktrees depuis main à jour. Un sous-agent par chantier.
- Chaque sous-agent : plan court (docs/specs/SPEC06_PLAN.md ou FIL_VENTE_PLAN.md), TDD,
  tests de son chantier verts, ruff vert, puis suite complète sur SA branche.
- Aucun sous-agent ne modifie un fichier listé comme commun hors de l'ordre défini à l'étape 0.

== ÉTAPE 2 — Fusion dans main, l'une après l'autre ==
1. Fusionner B en premier (pas de migration, plus petit et plus sûr). Relancer la suite
   complète sur main. Si elle échoue : corriger sur la branche B, ne pas fusionner A.
2. Rebaser A sur main, terminer les parties sur fichiers communs, relancer les tests de A puis
   la suite complète sur la branche A. Fusionner A. Relancer la suite complète sur main.
3. Couverture inchangée ou meilleure. Aucun seuil de CI abaissé. Note : la durée des tests
   Django est irrégulière (10 min à 2 h) ; c'est attendu, ne pas réduire la suite pour gagner
   du temps.

== ÉTAPE 3 — Déploiement STAGING uniquement ==
- Déployer main sur le staging (/srv/hayaflash, port 8020) avec la procédure de staging
  existante. Appliquer les migrations de A sur le staging.
- Ne JAMAIS toucher : la production (/srv/hayaflash-prod, port 8021), symain.africa ni
  services.symain.africa (8001/8002), la configuration Nginx/HestiaCP de l'hôte.
- Drapeaux de A laissés faux sur le staging, sauf CLIENT_CONFIRMATION_ENABLED activé
  uniquement sur le staging pour l'essai manuel.
- RIEN en production sans mon accord explicite.

== ÉTAPE 4 — Récapitulatif final ==
Dans le journal et dans ta réponse finale :
1. Fichiers modifiés, par chantier (et fichiers communs traités en séquence).
2. Résultats des tests : tests de chaque chantier, suite complète sur chaque branche, suite
   complète après chaque fusion, couverture, ruff.
3. Résumé de l'audit SPEC_06 (A1, A2, A3) et décisions appliquées, dont le sort de F2.3.
4. Points à valider à la main sur le staging, au minimum :
   - fil de vente : 360 px et desktop, fondu, réduction d'animation, onglet caché, aucun faux
     chiffre, toast de bienvenue ;
   - commande Distrib et commande boutique indépendante : numéro affiché, page de confirmation
     cliente, confirmer, annuler (stock remis), délai dépassé ;
   - numéro de paiement : saisie, mot de passe demandé, trace d'audit ;
   - boutique maison : aucun envoi, statistiques séparées.
5. Liste de ce qui reste à faire avant la production.
```
