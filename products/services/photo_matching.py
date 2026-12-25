"""Proposition de rattachement d'un envoi groupé de photos. N'écrit rien.

Convention HayaStudio : ``nom-du-produit__vue.jpg``, avec un numéro facultatif
pour une deuxième photo de la même vue (``robe-wax__detail-2.jpg``). Vues :
face, dos, detail, porte, libre.

Seuls les fichiers qui suivent cette convention sont rattachés par leur nom. Les
autres (IMG_1234.jpg…) vont, dans l'ordre d'envoi, sur les produits qui n'ont
pas encore de photo ; le reste est laissé au choix de la vendeuse.
"""

from __future__ import annotations

import posixpath
import re

from django.utils.text import slugify

from products.models import ProductMedia

SEPARATOR = "__"


def _key(name: str) -> str:
    return slugify(name.replace("_", " "))


product_key = _key  # nom public : HayaStudio produit ces noms, ce module les lit


def build_name(product_name: str, role: str) -> str:
    """``produit__vue`` (sans extension) : l'inverse exact de ``parse_studio_name``.
    Chaine vide si le produit n'a pas de nom utilisable ou si la vue est inconnue."""
    key = _key(product_name or "")
    if not key or role not in ProductMedia.Role.values:
        return ""
    return f"{key}{SEPARATOR}{role}"


def parse_studio_name(filename: str) -> tuple[str, str] | None:
    """``(produit, vue)`` si le fichier suit la convention, sinon None."""
    stem = posixpath.splitext(filename.replace("\\", "/").rsplit("/", 1)[-1])[0]
    stem = re.sub(r"\s*\(\d+\)$", "", stem)  # « (1) » ajouté par un second téléchargement
    if SEPARATOR not in stem:
        return None
    product, view = stem.rsplit(SEPARATOR, 1)
    role = slugify(re.sub(r"[-_ ]\d+$", "", view))  # « détail-2 » -> « detail »
    product = product.strip()
    if not _key(product) or role not in ProductMedia.Role.values:
        return None
    return product, role


def propose(filenames: list[str], products: list, position_ids: list[int]) -> list[dict]:
    """Une proposition par fichier, dans l'ordre d'envoi.

    ``products`` : produits de la boutique (``media`` préchargé).
    ``position_ids`` : produits affichés dans la grille, dans l'ordre des lignes.
    """
    by_key: dict[str, list] = {}
    for product in products:
        by_key.setdefault(_key(product.name), []).append(product)
    by_id = {p.pk: p for p in products}
    parsed = [parse_studio_name(name) for name in filenames]

    # Un produit désigné par un nom HayaStudio n'est pas aussi servi par position.
    named_ids = {
        by_key[_key(p[0])][0].pk for p in parsed if p and len(by_key.get(_key(p[0]), [])) == 1
    }
    free = [
        pk for pk in dict.fromkeys(position_ids)
        if pk in by_id and pk not in named_ids and not by_id[pk].images
    ]

    proposals = []
    for index, (filename, studio) in enumerate(zip(filenames, parsed)):
        row = {
            "index": index,
            "filename": filename,
            "product_id": None,
            "role": ProductMedia.Role.FREE.value,
            "match_kind": None,
            "new_name": "",
        }
        if studio:
            name, row["role"] = studio
            matches = by_key.get(_key(name), [])
            if len(matches) == 1:
                row["product_id"], row["match_kind"] = matches[0].pk, "name"
            elif not matches:
                row["new_name"] = name.replace("-", " ").replace("_", " ").strip().capitalize()
            # Deux produits du même nom : à la vendeuse de choisir.
        elif free:
            row["product_id"], row["match_kind"] = free.pop(0), "position"
        proposals.append(row)
    return proposals
