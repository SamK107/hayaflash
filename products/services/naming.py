"""Nom de produit sans ecrire (lot E / D2, docs/specs/LOT_E_SPEC.md).

La vendeuse touche des images ; le serveur verifie chaque valeur contre les
listes ci-dessous et compose le nom. Les choix sont ranges dans
``Product.characteristics`` (aucune variante creee). Un nom ecrit a la main
n'est jamais remplace.
"""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction

from products import catalog_defaults
from products.catalog_defaults import CHILD_SIZES, SIZES
from products.models import OTHER_TYPE, Product, ProductFamily, ProductType

logger = logging.getLogger(__name__)

BRAND_MAX_LENGTH = 40
MSG_TYPE = "Choisis le type d'article."
MSG_UNKNOWN = "Choix non reconnu. Recharge la page puis recommence."
MSG_BRAND = f"Marque trop longue ({BRAND_MAX_LENGTH} caractères au plus)."

PEOPLE = [("Femme", "user-round"), ("Homme", "user"), ("Enfant", "baby")]

# Type de la vente -> famille, tant que la boutique n'a encore rien utilise.
CATEGORY_FAMILY = {
    name: name
    for name in ("mode", "chaussures", "beaute", "electronique", "alimentation", "maison")
}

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

STATES = ["Neuf", "Occasion"]


def _flag(override: str, default: bool) -> bool:
    return default if not override else override == "oui"


def _family(code, name, icon, for_whom, colors, types) -> dict:
    """``types`` : (code, nom, icone, tailles, pour_qui, couleurs). « Autre » est
    ajoute a la fin, avec les reglages de la famille."""
    rows = [
        {
            "code": t_code,
            "name": t_name,
            "icon": t_icon or icon,
            "sizes": sizes,
            "for_whom": _flag(t_whom, for_whom),
            "colors": _flag(t_colors, colors),
        }
        for t_code, t_name, t_icon, sizes, t_whom, t_colors in types
    ]
    rows.append(
        {"code": OTHER_TYPE, "name": OTHER_TYPE, "icon": "package", "sizes": "",
         "for_whom": for_whom, "colors": colors}
    )
    return {"code": code, "name": name, "icon": icon, "for_whom": for_whom,
            "colors": colors, "types": rows}


def default_families() -> list[dict]:
    return [
        _family(code, name, icon, for_whom, colors, [
            (t_name, t_name, t_icon, sizes, t_whom, t_colors)
            for t_name, _plural, t_icon, sizes, t_whom, t_colors in types
        ])
        for code, name, icon, for_whom, colors, types in catalog_defaults.FAMILIES
    ]


def load_families() -> list[dict]:
    """Familles actives de la base ; vide ou illisible : la liste du code."""
    try:
        with transaction.atomic():
            families = list(ProductFamily.objects.filter(is_active=True))
            types: dict[int, list] = {}
            for t in ProductType.objects.filter(is_active=True, family__is_active=True):
                types.setdefault(t.family_id, []).append(
                    (t.code, t.name, t.icon, t.sizes, t.for_whom, t.colors)
                )
    except DatabaseError:
        logger.exception("Familles d'articles illisibles")
        return default_families()
    if not families:
        return default_families()
    return [
        _family(f.code, f.name, f.icon, f.for_whom, f.colors, types.get(f.pk, []))
        for f in families
    ]


def last_family(seller) -> str:
    """Famille du dernier produit de la boutique qui en a une."""
    rows = (
        Product.objects.filter(owner=seller)
        .order_by("-created_at", "-pk")
        .values_list("characteristics", flat=True)[:20]
    )
    return next((c["famille"] for c in rows if isinstance(c, dict) and c.get("famille")), "")


def screen_catalog(seller, category: str) -> dict:
    """Tout ce que les ecrans simples affichent, famille preselectionnee comprise."""
    families = load_families()
    known = [f["code"] for f in families]
    wanted = (last_family(seller), CATEGORY_FAMILY.get(category, ""))
    return {
        "families": families,
        "selected": next((code for code in wanted if code in known), ""),
        "for_whom": [{"value": value, "icon": icon} for value, icon in PEOPLE],
        "colors": [{"value": value, "hex": code} for value, code in COLORS],
        "sizes": [{"key": key, "values": values} for key, values in SIZES.items()],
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


def _strings(value) -> list[str]:
    """Liste de chaines ; une ancienne valeur (une seule chaine) est acceptee."""
    if isinstance(value, str):
        value = [value]
    value = value or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValidationError(MSG_UNKNOWN)
    return [v.strip() for v in value if v.strip()]


def colors_of(data: dict) -> list[str]:
    """Couleurs d'un envoi ou de ``characteristics``, ancien format compris."""
    for key in ("couleurs", "colors", "couleur", "color"):
        if data.get(key):
            return _strings(data[key])
    return []


def _colors(choices: dict) -> list[str]:
    chosen = colors_of(choices)
    palette = [value for value, _ in COLORS]
    if any(value not in palette for value in chosen):
        raise ValidationError(MSG_UNKNOWN)
    return [value for value in palette if value in chosen]


def _sizes(choices: dict, group: str, for_whom: str) -> list[str]:
    chosen = _strings(choices.get("sizes"))
    if for_whom == "Enfant":
        group = CHILD_SIZES.get(group, group)
    allowed = SIZES.get(group, [])
    if any(value not in allowed for value in chosen):
        raise ValidationError(MSG_UNKNOWN)
    return [value for value in allowed if value in chosen]  # dans l'ordre de la liste


def _family_and_type(choices: dict) -> tuple[dict | None, dict | None]:
    families = load_families()
    family_code = _one_of(choices, "family", [f["code"] for f in families])
    family = next((f for f in families if f["code"] == family_code), None)
    type_code = _text(choices, "type")
    if not type_code:
        return family, None
    row = next((t for t in family["types"] if t["code"] == type_code), None) if family else None
    if row is None:  # un type appartient toujours a la famille choisie
        raise ValidationError(MSG_UNKNOWN)
    return family, row


def compose_product(*, seller, choices: dict, name: str = "", description: str = "") -> dict:
    """Verifie les choix et rend ``{name, description, characteristics}``.

    Une valeur inconnue est refusee ; « Pour qui » ou une couleur qui n'ont pas
    de sens pour le type sont ignores.
    """
    family, article_type = _family_and_type(choices)
    for_whom = _one_of(choices, "for_whom", [value for value, _ in PEOPLE])
    colors = _colors(choices)
    applies = article_type or family
    if applies:  # sans famille (nom ecrit), rien a ecarter
        for_whom = for_whom if applies["for_whom"] else ""
        colors = colors if applies["colors"] else []
    state = _one_of(choices, "state", STATES)
    sizes = _sizes(choices, article_type["sizes"] if article_type else "", for_whom)
    brand = " ".join(_text(choices, "brand").split())
    if len(brand) > BRAND_MAX_LENGTH:
        raise ValidationError(MSG_BRAND)

    name = (name or "").strip()
    if not name:
        if not article_type:
            raise ValidationError(MSG_TYPE)
        # « Autre » n'est pas un nom : « Article N ».
        other = article_type["code"] == OTHER_TYPE
        base = propose_product_name(seller) if other else article_type["name"]
        name = " ".join(part for part in (base, for_whom.lower(), brand) if part)
        if len(colors) == 1:
            name = f"{name} · {colors[0]}"

    description = (description or "").strip()
    if not description:
        details = [
            f"Couleurs : {', '.join(colors)}" if len(colors) > 1 else "",
            f"Taille : {', '.join(sizes)}" if sizes else "",
            state,
        ]
        description = " · ".join(part for part in details if part)

    characteristics = {
        "famille": family["code"] if family else "",
        "type": article_type["code"] if article_type else "",
        "pour_qui": for_whom,
        "couleurs": colors,
        "tailles": sizes,
        "marque": brand,
        "etat": state,
    }
    return {
        "name": name,
        "description": description,
        "characteristics": {key: value for key, value in characteristics.items() if value},
    }
