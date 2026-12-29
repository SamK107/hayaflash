# SPEC_06 — Confirmation par la cliente, boutiques maison, numéro de paiement

Statut : **BROUILLON du 06/12/2026, à valider par le mainteneur. Aucune implémentation avant son feu vert explicite.**
Contexte : pilote « boutiques maison » (3 boutiques créées par l'équipe HayaFlash, rattachées à un grossiste Distrib, ventes programmées sur les mêmes créneaux) pour animer le Marché et produire des preuves sociales réelles.
Documents liés : `SPEC_03_DISTRIB_V1.md`, `SPEC_04_STATUTS_LIVRAISON_PAIEMENT.md` (§ 2, § 8, § 13), `docs/ROADMAP_V2_V3.md`.

---

## 0. Périmètre et hors périmètre

**Dans le périmètre**
- **A. Audits préalables** (à faire en premier, avec preuves : fichier, ligne, test) : A1 numéros affichés côté cliente ; A2 changement de numéro et numéro de paiement ; A3 état réel de SPEC_04 dans le code.
- **F1.** Confirmation de la commande par la cliente (lien, page récapitulative, boutons).
- **F2.** Boutiques maison (marquage, numéros fictifs sûrs, aucun message envoyé).
- **F3.** Numéro de paiement distinct du numéro de connexion, et changement de numéro.

**Hors périmètre**
- « Questions de la vente » (vague 3, SPEC_05 § 9).
- Plages horaires communes (reportées ; pour le pilote, programmation manuelle).
- API WhatsApp Business et envoi automatique (V2, quand le volume le justifiera).
- Réinitialisation de mot de passe par OTP SMS (V2 déjà prévue).
- Déploiement, push, merge, toute action sur staging, production ou VPS.

---

## A. Audits préalables

Chaque audit produit un court rapport dans `docs/releases/reports/pending/AUDIT_SPEC06.md` : constat, fichier et ligne, capture du rendu si utile, et risque. **Aucun code modifié pendant les audits.**

### A1. Numéros affichés côté cliente
Lister **tous** les endroits où un numéro de téléphone peut apparaître côté cliente ou dans un message qui lui est destiné :
- page boutique, page de vente, page produit, page Marché, page de commande réussie, reçu (`receipt_token`), page de suivi (si SPEC_04 § 8 est implémenté) ;
- messages générés : `build_whatsapp_order_message`, `build_whatsapp_share_url`, tout modèle de SMS ou d'e-mail ;
- QR code, balises meta et Open Graph, données structurées, réponses JSON de l'API publique ;
- notifications (`notifications.send_notification`) et tout envoi déclenché vers le numéro de la boutique.

Pour chaque endroit, indiquer **quel numéro** est affiché :
- produit venant d'un grossiste Distrib → doit être `Distributor.orange_money_number`, jamais celui de la revendeuse ;
- boutique indépendante → numéro de la vendeuse (champ exact à identifier, voir SPEC_04 § 13.1 « à vérifier »).

**Résultat attendu :** confirmation (ou non) qu'une boutique affiliée à un grossiste n'expose jamais son propre numéro, ce qui conditionne l'usage de numéros fictifs pour les boutiques maison (F2).

### A2. Changement de numéro et numéro de paiement
Vérifier et documenter :
1. Le numéro de connexion (`User` / `SellerProfile`) peut-il être modifié aujourd'hui ? Par qui (vendeuse, admin) ? Avec quelle vérification ?
2. Si l'admin change le numéro dans l'admin Django : la boutique garde-t-elle son historique (ventes, commandes, abonnement, lien partenaire, rattachement Distrib, `UnhonoredOrder`) ? Les clés étrangères pointent-elles vers l'utilisateur et non vers le numéro ?
3. Existe-t-il un champ distinct pour le numéro qui reçoit les paiements ? Lequel est utilisé dans le message de confirmation et sous le bouton « Commandé » ?
4. Le numéro sert-il de clé ailleurs (liste préalable des revendeuses Distrib, blocage, attribution partenaire, Orange Money des abonnements) ? Conséquences d'un changement.

### A3. État de SPEC_04 dans le code
SPEC_04 a été validée le 7 nov. 2026 mais son implémentation n'est pas confirmée. Indiquer ce qui existe : `payment_status`, `payment_receiver`, `delivery_mode`, `tracking_token`, page de suivi, fenêtre de livraison, corrections. **F1 s'appuie sur ce qui existe ; ne rien réimplémenter de SPEC_04 dans cette spec.**

---

## F1. Confirmation de la commande par la cliente

### F1.1 Objectif
Remplacer l'appel systématique de chaque cliente par une confirmation en un clic. L'appel devient l'exception (clientes qui n'ont pas répondu).

### F1.2 Modèle (nouvel axe, indépendant de `OrderStatus`)
Même logique que SPEC_04 : on **ajoute** un axe, on ne modifie pas les statuts existants.

| Champ (sur `Order`) | Type | Valeurs |
|---|---|---|
| `client_confirmation` | CharField | `awaiting` (défaut), `confirmed`, `declined`, `expired` |
| `client_confirmation_token` | CharField, unique | Aléatoire, long, sans donnée personnelle (même principe que `receipt_token`) |
| `client_confirmed_at` | DateTime, nullable | |
| `client_confirmation_deadline` | DateTime, nullable | Calculée à la création de la commande |

Commandes existantes : `client_confirmation` reste vide ou `awaiting` sans délai (aucun effet rétroactif). À trancher dans la migration, **sans `RunPython` lourd**.

### F1.3 Parcours
1. **Commande passée** pendant la vente flash → la page de commande réussie affiche immédiatement le récapitulatif et le bouton « Oui, je confirme ma commande », plus le lien à garder.
2. **Envoi du lien** : dans le tableau de bord de la personne qui gère la commande (vendeuse indépendante, ou grossiste pour Distrib), un bouton « Envoyer la demande de confirmation » ouvre WhatsApp avec un message pré-rempli contenant le lien (réutiliser `build_whatsapp_order_message` / `build_whatsapp_share_url`). **Distrib : le message part du numéro du grossiste, jamais de celui de la revendeuse** (décision du 23 oct. 2026 : pas de WhatsApp entre revendeuse et cliente).
3. **Page de confirmation publique** (`/c/<token>/`) :
   - photo du produit, nom, variante, quantité, prix, frais de livraison, total ;
   - zone de livraison (sans l'adresse complète ni le téléphone de la cliente) ;
   - **numéro qui recevra le paiement** (règle F3) et l'avertissement de paiement existant ;
   - bouton principal **« Oui, je confirme ma commande »** (couleur principale orange ou verte, **jamais rouge**) ;
   - lien secondaire « Annuler ma commande » (avec confirmation) ;
   - après action : message clair et état figé (« Commande confirmée le … »).
4. **Côté gestion** : badge visible sur chaque commande (« Confirmée par la cliente », « En attente », « Annulée par la cliente », « Délai dépassé ») et filtre « À relancer ».

### F1.4 Règles
- **R-C1.** La confirmation cliente ne remplace pas la confirmation de stock par la vendeuse (`confirm`) : les deux existent, dans n'importe quel ordre.
- **R-C2.** « Annuler » par la cliente utilise le service d'annulation existant (mêmes conditions : commande `pending`/`confirmed`, livraison non commencée) et remet le stock comme aujourd'hui. Si l'annulation n'est plus possible, la page l'indique et invite à contacter le numéro affiché.
- **R-C3.** Délai par défaut : **2 heures** après la commande (réglable par l'admin, sans redéploiement). À échéance : passage en `expired` **sans annulation automatique** par défaut. Drapeau `CLIENT_CONFIRMATION_AUTO_CANCEL` (faux) pour activer plus tard l'annulation automatique avec remise en stock.
- **R-C4.** `declined` ou `expired` ne crée **pas** de `UnhonoredOrder` : seul l'échec de livraison compte, comme aujourd'hui. (À valider : D1.)
- **R-C5.** Le jeton n'expose aucune donnée personnelle de la cliente ; la page est en `noindex`.
- **R-C6.** Drapeau global `CLIENT_CONFIRMATION_ENABLED` (faux par défaut) pour activer la fonction sans redéploiement.

---

## F2. Boutiques maison

### F2.1 Objectif
Permettre à l'équipe de créer des boutiques réelles (vrais produits, vraies livraisons par le grossiste) pour le pilote, distinguées des inscriptions de vraies vendeuses.

### F2.2 Modèle
- `SellerProfile.is_house_shop` (booléen, faux par défaut), modifiable **uniquement par l'admin**.
- Filtre et colonne dans l'admin ; exclusion ou distinction dans les statistiques globales (vendeuses directes / boutiques affiliées / boutiques maison / grossistes).
- **Alerte admin** quand une vraie vendeuse s'inscrit seule (souhait du 3 déc. 2026) : mention dans le tableau de bord admin (liste « Nouvelles inscriptions à prendre en charge »), sans envoi externe.

### F2.3 Numéros fictifs
- Utilisables **uniquement** si l'audit A1 confirme qu'une boutique affiliée n'expose jamais son numéro.
- Plage réservée **qui ne peut pas correspondre à un numéro réel** mais passe la validation existante (indicatif choisi à la saisie, numéro normalisé). Claude Code propose la plage après lecture du validateur ; elle est documentée dans le code (constante) et dans cette spec.

**Plage retenue (phase 1, audit A1 concluant)** : `+223 01 00 00 00` à `+223 01 00 99 99`, constante `HOUSE_PHONE_PREFIX` dans `accounts/services/house_shops.py`. Un numéro national malien compte 8 chiffres et ne commence pas par 0 (à confirmer par le mainteneur sur le plan de numérotation officiel). La plage commence par « 01 » parce que le formulaire d'invitation du grossiste refuse une saisie débutant par « 00 ». Connexion : saisir le numéro complet avec `+223` (sans indicatif, le 0 initial est retiré par le formulaire).

- **R-M1.** Aucun SMS, WhatsApp ou notification n'est jamais envoyé vers un numéro de boutique maison, même si `SMS_NOTIFICATIONS_ENABLED` devient vrai (garde explicite + test).
- **R-M2.** Les numéros fictifs sont pré-enregistrés par le grossiste dans sa liste de revendeuses Distrib (vérification existante à la création de boutique).
- **R-M3.** Abonnement des boutiques maison : plan attribué par l'admin, aucun paiement Orange Money déclenché.
- **R-M4.** Mot de passe : gestion par l'admin uniquement (pas de procédure WhatsApp, inutilisable sur un numéro fictif).
- **R-M5.** Aucune commission HayaFlash sur les ventes d'une boutique maison (lot A,
  `DISTRIB_COMMISSION_V2_ENABLED`).

---

**Décisions du 28/12/2026.** Trois boutiques maison, une par rayon, pouvant chacune vendre les articles de
plusieurs grossistes (décomptes séparés). Badge public « Haya Boutique » à développer (F-257). Plan Pro sans
échéance, confirmation des commandes par l'équipe sous 48 h, reversement hors application :
`docs/RUNBOOK_BOUTIQUES_MAISON.md`.

## F3. Numéro de paiement distinct et changement de numéro

### F3.1 Objectif
Dissocier le **numéro de connexion** (identité du compte) du **numéro qui reçoit les paiements des clientes** (affiché dans la confirmation et sous le bouton « Commandé »), et permettre de changer l'un ou l'autre en gardant la boutique et tout son historique.

### F3.2 Modèle
- `SellerProfile.payment_phone` (+ indicatif, normalisé, même validateur que l'inscription), **facultatif**.
- Règle d'affichage (complète SPEC_04 § 13.2) :
  1. produit venant d'un grossiste Distrib → `Distributor.orange_money_number` (inchangé) ;
  2. sinon `SellerProfile.payment_phone` s'il est renseigné ;
  3. sinon le numéro de connexion de la vendeuse.
- Le numéro affiché est figé sur la commande au moment de la création (`Order.payment_phone_snapshot`), pour qu'un changement ultérieur ne modifie pas les commandes en cours. (À valider : D3.)

**Exception « boutique maison » (règle 9, 28/12/2026).** Aucun numéro n'est montré à la cliente (page de vente,
page de confirmation, message WhatsApp) ; le texte « Paiement à la livraison : espèces ou mobile money, après
avoir vu l'article. » le remplace. Aucune donnée supprimée : le numéro reste figé sur la commande.

### F3.3 Interface vendeuse
- À l'inscription : case facultative « Mes clientes paient sur un autre numéro Orange Money ».
- Dans la boutique : bouton **« Numéro qui reçoit les paiements de mes clientes »**.
- Texte explicatif obligatoire, visible à côté du champ :
  > « Ce numéro est affiché à tes clientes pour qu'elles te paient directement. HayaFlash ne prélève rien sur ce numéro et ne te demandera jamais ton code secret Orange Money. »
- Modification protégée par la **ressaisie du mot de passe**, tracée dans `AuditLog` (ancien et nouveau numéro masqués partiellement), et signalée dans l'admin (« numéro de paiement modifié le … »).

### F3.4 Changement du numéro de connexion
- **V1 : par l'admin uniquement**, sur demande de la vendeuse (procédure support existante), après vérification d'identité hors plateforme. L'historique est conservé (selon le résultat de A2). Trace `AuditLog`.
- **V2 : en libre-service** avec code OTP par SMS (déjà prévu pour la réinitialisation de mot de passe).
- Conséquences à traiter selon A2 : liste préalable Distrib, attribution partenaire, blocage, abonnement.

---

## 9. Décisions à valider avant implémentation

| Id | Question | Proposition | Alternative |
|---|---|---|---|
| **D1** | Une commande « annulée par la cliente » ou « délai dépassé » compte-t-elle dans le blocage (3 / 30 j) ? | Non, seul l'échec de livraison compte | Compter `declined` après confirmation de stock |
| **D2** | Délai de confirmation | 2 h, réglable par l'admin | 1 h (ventes flash courtes) |
| **D3** | Figer le numéro de paiement sur la commande | Oui (`payment_phone_snapshot`) | Toujours lire le numéro actuel |
| **D4** | Annulation automatique à échéance | Non par défaut (drapeau faux) | Oui, avec remise en stock |
| **D5** | Numéros fictifs des boutiques maison | Oui, si A1 est concluant | Cartes SIM réelles |

---

## 10. Tests attendus (écrits avant le code)

- **F1** : création du jeton à la commande ; page publique sans téléphone ni adresse complète de la cliente ; confirmer → `confirmed` ; annuler → service d'annulation existant, stock remis ; annulation refusée si livraison commencée ; échéance → `expired` sans annulation (drapeau faux) puis avec annulation (drapeau vrai) ; drapeau global faux → aucun bouton ni lien ; Distrib : message de confirmation construit avec le numéro du grossiste ; `declined`/`expired` ne créent pas de `UnhonoredOrder`.
- **F2** : `is_house_shop` modifiable par l'admin seulement ; aucun envoi vers une boutique maison même avec `SMS_NOTIFICATIONS_ENABLED=True` ; statistiques séparées ; liste « Nouvelles inscriptions » sans les boutiques maison.
- **F3** : règle d'affichage dans les trois cas ; snapshot sur la commande ; modification refusée sans mot de passe ; trace `AuditLog` ; changement du numéro de connexion par l'admin sans perte d'historique.
- **Non-régression** : tableau de bord, comptages, `UnhonoredOrder`, Distrib, tests existants inchangés.

---

## 11. Déploiement

- Migrations additives uniquement (aucune suppression, pas de `RunPython` lourd).
- Drapeaux faux par défaut : `CLIENT_CONFIRMATION_ENABLED`, `CLIENT_CONFIRMATION_AUTO_CANCEL`.
- Ordre : staging, essai de bout en bout (commande, lien, confirmation, annulation, numéro affiché Distrib et indépendant), puis production après feu vert. La production a de vrais utilisateurs : rien ne doit casser.

---

## 12. Prompt Claude Code (à lancer après validation de cette spec)

```
Lis docs/specs/SPEC_06_CONFIRMATION_CLIENTE_NUMEROS.md, SPEC_04 et SPEC_03.

Étape 1 — Audits A1, A2, A3 uniquement. Aucun code modifié. Rapport dans
docs/releases/reports/pending/AUDIT_SPEC06.md avec fichiers et lignes. Arrête-toi
et attends ma validation.

Étape 2 (après mon feu vert) — Implémente F1, F2, F3 selon la spec et les décisions
D1 à D5 telles que je les aurai tranchées. Méthode : brainstorming sans question,
writing-plans, executing-plans en ligne, TDD, verification-before-completion.
Règles de CLAUDE.md (section « Règles SDD ») et docs/EXECUTION_V2.md. Ruff comme la CI.
Migrations additives, drapeaux faux par défaut. Branche task/spec06 en worktree.
Hors périmètre : déploiement, push, merge, staging, production, VPS.
Livrables : docs/specs/SPEC06_PLAN.md, journal, rapport final.
```
