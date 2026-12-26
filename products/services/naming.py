"""Nom de produit sans ecrire (lot E / D2, docs/specs/LOT_E_SPEC.md).

La vendeuse touche des images ; le serveur verifie chaque valeur contre les
listes ci-dessous et compose le nom. Les choix sont ranges dans
``Product.characteristics`` (aucune variante creee). Un nom ecrit a la main
n'est jamais remplace.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

from products.models import Product

OTHER_TYPE = "Autre"
OTHER_BRAND = "Autre marque"
BRAND_MAX_LENGTH = 40
MSG_TYPE = "Choisis le type d'article."
MSG_UNKNOWN = "Choix non reconnu. Recharge la page puis recommence."
MSG_BRAND = f"Marque trop longue ({BRAND_MAX_LENGTH} caractères au plus)."

# Groupes de tailles.
SIZES = {
    "lettres": ["XS", "S", "M", "L", "XL", "2XL", "3XL"],
    "pantalon": [str(n) for n in range(28, 45, 2)],
    "enfant": [f"{n} ans" for n in range(2, 15, 2)],
    "pointure": [str(n) for n in range(36, 47)],
    "ml": ["30 ml", "50 ml", "100 ml"],
}
CLOTHING = ("lettres", "pantalon")  # remplaces par les ages pour un enfant

PEOPLE = [("Femme", "user-round"), ("Homme", "user"), ("Enfant", "baby")]

# Categorie -> (valeur, icone Lucide, groupe de tailles).
TYPES = {
    "mode": [
        ("Robe", "shirt", "lettres"),
        ("Boubou", "shirt", "lettres"),
        ("Chemise", "shirt", "lettres"),
        ("Pantalon", "tag", "pantalon"),
        ("T-shirt", "shirt", "lettres"),
        ("Jupe", "tag", "lettres"),
        ("Sac", "shopping-bag", None),
        ("Foulard", "tag", None),
    ],
    "chaussures": [
        (name, "footprints", "pointure")
        for name in ("Chaussures", "Sandales", "Baskets", "Talons", "Bottes")
    ],
    "beaute": [
        ("Parfum", "spray-can", "ml"),
        ("Crème", "droplet", None),
        ("Maquillage", "sparkles", None),
        ("Savon", "bath", None),
        ("Huile", "droplet", None),
        ("Perruque", "scissors", None),
        ("Mèches", "scissors", None),
    ],
    "electronique": [
        ("Téléphone", "smartphone", None),
        ("Écouteurs", "headphones", None),
        ("Chargeur", "plug", None),
        ("Montre", "watch", None),
        ("Télévision", "tv", None),
        ("Ventilateur", "fan", None),
    ],
    "alimentation": [
        ("Riz", "wheat", None),
        ("Huile", "droplet", None),
        ("Sucre", "package", None),
        ("Lait", "milk", None),
        ("Jus", "cup-soda", None),
        ("Épices", "flame", None),
    ],
    "maison": [
        ("Drap", "bed", None),
        ("Rideau", "blinds", None),
        ("Tapis", "square", None),
        ("Marmite", "cooking-pot", None),
        ("Vaisselle", "utensils", None),
        ("Lampe", "lamp", None),
    ],
}
FOR_WHOM_CATEGORIES = ("mode", "chaussures")

COLORS = [
    ("Noir", "#111111"),
    ("Blanc", "#FFFFFF"),
    ("Gris", "#9CA3AF"),
    ("Beige", "#E3D3B0"),
    ("Marron", "#7B4A26"),
    ("Rouge", "#DC2626"),
    ("Rose", "#F472B6"),
    ("Orange", "#F97316"),
    ("Jaune", "#FACC15"),
    ("Vert", "#16A34A"),
    ("Bleu", "#2563EB"),
    ("Violet", "#7C3AED"),
    ("Doré", "#C9A227"),
    ("Argenté", "#C0C7CF"),
]

BRANDS = {
    "chaussures": ["Nike", "Adidas", "Puma"],
    "electronique": ["Samsung", "Tecno", "Infinix", "iPhone", "Itel"],
}

STATES = ["Neuf", "Occasion"]


def catalog_for(category: str) -> dict:
    """Les choix proposes pour une categorie de vente (ecrans et controle)."""
    types = [
        {"value": value, "icon": icon, "sizes": sizes or ""}
        for value, icon, sizes in TYPES.get(category, [])
    ]
    types.append({"value": OTHER_TYPE, "icon": "package", "sizes": ""})
    people = PEOPLE if category in FOR_WHOM_CATEGORIES else []
    groups = {t["sizes"] for t in types if t["sizes"]}
    if people and groups.intersection(CLOTHING):
        groups.add("enfant")
    return {
        "types": types,
        "for_whom": [{"value": value, "icon": icon} for value, icon in people],
        "colors": [{"value": value, "hex": code} for value, code in COLORS],
        "sizes": [{"key": key, "values": values} for key, values in SIZES.items() if key in groups],
        "brands": [*BRANDS.get(category, []), OTHER_BRAND],
        "states": list(STATES),
    }


def propose_product_name(seller) -> str:
    """« Article N », N = nombre de produits de la boutique + 1."""
    return f"Article {Product.objects.filter(owner=seller).count() + 1}"


def _text(choices: dict, key: str) -> str:
    value = choices.get(key) or ""
    if not isinstance(value, str):
        raise ValidationError(MSG_UNKNOWN)
    return value.strip()


def _one_of(choices: dict, key: str, allowed) -> str:
    value = _text(choices, key)
    if value and value not in allowed:
        raise ValidationError(MSG_UNKNOWN)
    return value


def _sizes(choices: dict, catalog: dict, article_type: str, for_whom: str) -> list[str]:
    chosen = choices.get("sizes") or []
    if not isinstance(chosen, list) or not all(isinstance(v, str) for v in chosen):
        raise ValidationError(MSG_UNKNOWN)
    group = next((t["sizes"] for t in catalog["types"] if t["value"] == article_type), "")
    if group in CLOTHING and for_whom == "Enfant":
        group = "enfant"
    allowed = SIZES.get(group, [])
    if any(value not in allowed for value in chosen):
        raise ValidationError(MSG_UNKNOWN)
    return [value for value in allowed if value in chosen]  # dans l'ordre de la liste


def _brand(choices: dict, catalog: dict) -> str:
    brand = _one_of(choices, "brand", catalog["brands"])
    if brand != OTHER_BRAND:
        return brand
    written = " ".join(_text(choices, "brand_other").split())
    if len(written) > BRAND_MAX_LENGTH:
        raise ValidationError(MSG_BRAND)
    return written


def compose_product(
    *, seller, category: str, choices: dict, name: str = "", description: str = ""
) -> dict:
    """Verifie les choix et rend ``{name, description, characteristics}``."""
    catalog = catalog_for(category)
    article_type = _one_of(choices, "type", [t["value"] for t in catalog["types"]])
    for_whom = _one_of(choices, "for_whom", [p["value"] for p in catalog["for_whom"]])
    color = _one_of(choices, "color", [c["value"] for c in catalog["colors"]])
    state = _one_of(choices, "state", STATES)
    sizes = _sizes(choices, catalog, article_type, for_whom)
    brand = _brand(choices, catalog)

    name = (name or "").strip()
    if not name:
        if not article_type:
            raise ValidationError(MSG_TYPE)
        # « Autre » n'est pas un nom : « Article N ».
        base = propose_product_name(seller) if article_type == OTHER_TYPE else article_type
        name = " ".join(part for part in (base, for_whom.lower(), brand) if part)
        if color:
            name = f"{name} · {color}"

    description = (description or "").strip()
    if not description:
        details = [f"Taille : {', '.join(sizes)}" if sizes else "", state]
        description = " · ".join(part for part in details if part)

    characteristics = {
        "type": article_type,
        "pour_qui": for_whom,
        "couleur": color,
        "tailles": sizes,
        "marque": brand,
        "etat": state,
    }
    return {
        "name": name,
        "description": description,
        "characteristics": {key: value for key, value in characteristics.items() if value},
    }
