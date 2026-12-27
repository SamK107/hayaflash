"""Familles et types d'articles de depart (spec lot E § Corrections du 27/12).

Donnees pures : migration de remplissage (products.0015) et secours si la table
est vide ou illisible. L'admin modifie ensuite la base, pas ce fichier.
"""

# Ordre : famille (code, nom, icone Lucide, pour qui, couleurs, types) ;
# type (nom, pluriel, icone, groupe de tailles, pour qui, couleurs).
# Pour un type, "" = comme la famille, "oui" / "non" = exception.


def _t(name, plural, icon, sizes="", for_whom="", colors=""):
    return (name, plural, icon, sizes, for_whom, colors)


FAMILIES = [
    ("mode", "Mode", "shirt", True, True, [
        _t("Robe", "Robes", "shirt", "lettres"),
        _t("Boubou", "Boubous", "shirt", "lettres"),
        _t("Chemise", "Chemises", "shirt", "lettres"),
        _t("T-shirt", "T-shirts", "shirt", "lettres"),
        _t("Pantalon", "Pantalons", "tag", "pantalon"),
        _t("Jupe", "Jupes", "tag", "lettres"),
        _t("Ensemble", "Ensembles", "layers", "lettres"),
        _t("Pagne", "Pagnes", "layers"),
        _t("Foulard", "Foulards", "ribbon"),
        _t("Bazin", "Bazins", "layers"),
        _t("Tissu", "Tissus", "scissors"),
        _t("Voile/Hijab", "Voiles", "ribbon"),
        _t("Abaya", "Abayas", "shirt", "lettres"),
        _t("Jean", "Jeans", "tag", "pantalon"),
        _t("Sous-vêtements", "Sous-vêtements", "tag", "lettres"),
    ]),
    ("chaussures", "Chaussures", "footprints", True, True, [
        _t(name, name, "footprints", "pointure")
        for name in ("Chaussures", "Sandales", "Baskets", "Talons", "Bottes",
                     "Babouches", "Claquettes", "Mocassins")
    ]),
    ("sacs", "Sacs", "shopping-bag", True, True, [
        _t("Sac à main", "Sacs à main", "shopping-bag"),
        _t("Sac à dos", "Sacs à dos", "backpack"),
        _t("Pochette", "Pochettes", "shopping-bag"),
        _t("Portefeuille", "Portefeuilles", "wallet"),
        _t("Valise", "Valises", "luggage"),
    ]),
    ("beaute", "Beauté", "sparkles", False, False, [
        _t("Crème", "Crèmes", "droplet"),
        _t("Savon", "Savons", "bath"),
        _t("Huile de beauté", "Huiles de beauté", "droplet"),
        _t("Maquillage", "Maquillage", "paintbrush", colors="oui"),
        _t("Perruque", "Perruques", "scissors", colors="oui"),
        _t("Mèches", "Mèches", "scissors", colors="oui"),
        _t("Déodorant", "Déodorants", "spray-can"),
    ]),
    ("parfums", "Parfums", "spray-can", True, False, [
        _t("Parfum", "Parfums", "spray-can", "ml"),
        _t("Brume", "Brumes", "cloud", "ml"),
        _t("Encens (wusulan)", "Encens", "flame", for_whom="non"),
    ]),
    ("bijoux", "Montres et bijoux", "gem", True, True, [
        _t("Montre", "Montres", "watch"),
        _t("Collier", "Colliers", "gem"),
        _t("Bracelet", "Bracelets", "circle-dot"),
        _t("Bague", "Bagues", "gem"),
        _t("Boucles d'oreilles", "Boucles d'oreilles", "ear"),
        _t("Parure", "Parures", "crown"),
    ]),
    ("chapeaux", "Chapeaux", "hard-hat", True, True, [
        _t("Chapeau", "Chapeaux", "hard-hat"),
        _t("Casquette", "Casquettes", "hard-hat"),
        _t("Bonnet", "Bonnets", "hard-hat"),
    ]),
    ("electronique", "Électronique", "smartphone", False, True, [
        _t("Téléphone", "Téléphones", "smartphone"),
        _t("Écouteurs", "Écouteurs", "headphones"),
        _t("Chargeur", "Chargeurs", "plug"),
        _t("Télévision", "Télévisions", "tv"),
        _t("Ventilateur", "Ventilateurs", "fan"),
        _t("Enceinte", "Enceintes", "speaker"),
        _t("Montre connectée", "Montres connectées", "watch"),
        _t("Batterie externe", "Batteries externes", "battery-charging"),
    ]),
    ("alimentation", "Alimentation et boissons", "utensils", False, False, [
        _t("Riz", "Riz", "wheat"),
        _t("Huile alimentaire", "Huiles alimentaires", "droplet"),
        _t("Sucre", "Sucre", "package"),
        _t("Lait", "Lait", "milk"),
        _t("Jus", "Jus", "cup-soda"),
        _t("Boisson", "Boissons", "glass-water"),
        _t("Épices", "Épices", "flame"),
        _t("Thé", "Thé", "coffee"),
    ]),
    ("maison", "Maison", "lamp", False, True, [
        _t("Drap", "Draps", "bed"),
        _t("Rideau", "Rideaux", "blinds"),
        _t("Tapis", "Tapis", "square"),
        _t("Marmite", "Marmites", "cooking-pot"),
        _t("Vaisselle", "Vaisselle", "utensils"),
        _t("Lampe", "Lampes", "lamp"),
    ]),
    ("autre", "Autre", "package", False, True, []),
]

# Anciens types deja enregistres sur des produits.
LEGACY_PLURALS = {"Sac": "Sacs", "Huile": "Huiles"}

# Icones Lucide (static/vendor/lucide) proposees dans l'admin.
ICONS = sorted(
    {family[2] for family in FAMILIES}
    | {t[2] for family in FAMILIES for t in family[5]}
    | {"baby", "briefcase", "camera", "candy", "glasses", "user", "user-round", "wind"}
)

# Groupes de tailles fixes (les valeurs restent dans le code).
SIZES = {
    "lettres": ["XS", "S", "M", "L", "XL", "2XL", "3XL"],
    "pantalon": [str(n) for n in range(28, 45, 2)],
    "enfant": [f"{n} ans" for n in range(2, 15, 2)],
    "pointure": [str(n) for n in range(36, 47)],
    "enfant_pointure": [str(n) for n in range(20, 36)],
    "ml": ["3 ml", "6 ml", "12 ml", "30 ml", "50 ml", "100 ml"],
}
# Groupe adulte -> groupe montre pour un enfant.
CHILD_SIZES = {"lettres": "enfant", "pantalon": "enfant", "pointure": "enfant_pointure"}
# Groupes que l'admin peut choisir pour un type.
SIZE_CHOICES = [
    ("", "Aucune"),
    ("lettres", "XS à 3XL (enfant : âges)"),
    ("pantalon", "Pantalon 28 à 44 (enfant : âges)"),
    ("pointure", "Pointures 36 à 46 (enfant : 20 à 35)"),
    ("ml", "Contenance en ml"),
]
