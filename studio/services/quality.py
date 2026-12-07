"""Repere un detourage douteux (fragmente ou flou) pour AVERTIR la vendeuse, jamais bloquer.

Mesures sur le masque alpha reduit (128 px) : part de pixels semi-transparents (bords baveux,
fond restant), et morceaux distincts. Seuils regles sur 28 photos reelles (HAYASTUDIO_MESURES.md).
Un resultat sans avertissement n'est pas pour autant garanti bon : l'apercu reste la reference.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

SIDE = 128
SOLID = 200
VISIBLE = 24
MIN_PIECE_SHARE = 0.03  # un morceau compte a partir de 3 % de la surface detouree


@dataclass(frozen=True)
class Metrics:
    fuzzy: float  # part de pixels semi-transparents parmi les pixels visibles
    pieces: int  # morceaux distincts significatifs
    main_share: float  # part du plus gros morceau


def measure(rgba: Image.Image) -> Metrics:
    alpha = rgba.getchannel("A") if rgba.mode == "RGBA" else rgba.convert("L")
    alpha = alpha.copy()
    alpha.thumbnail((SIDE, SIDE), Image.BOX)
    w, h = alpha.size
    data = alpha.tobytes()
    visible = sum(1 for v in data if v > VISIBLE)
    weak = sum(1 for v in data if VISIBLE < v <= SOLID)
    seen = bytearray(w * h)
    sizes = []
    for start, value in enumerate(data):
        if value <= VISIBLE or seen[start]:
            continue
        seen[start] = 1
        stack, n = [start], 0
        while stack:
            i = stack.pop()
            n += 1
            x = i % w
            for j in (i - w, i + w, i - 1 if x else -1, i + 1 if x < w - 1 else -1):
                if 0 <= j < w * h and not seen[j] and data[j] > VISIBLE:
                    seen[j] = 1
                    stack.append(j)
        sizes.append(n)
    total = sum(sizes)
    if not total:
        return Metrics(0.0, 0, 0.0)
    pieces = sum(1 for s in sizes if s / total >= MIN_PIECE_SHARE)
    return Metrics(weak / visible, pieces, max(sizes) / total)


FUZZY_LIMIT = 0.18  # photos reelles : max 0,16 sur les bons resultats, min 0,21 sur les resultats flous
WARNING_MESSAGE = (
    "Vérifie bien le résultat : le détourage semble incomplet. "
    "Si besoin, reprends la photo avec un seul produit sur un fond uni."
)


def is_doubtful(rgba: Image.Image) -> bool:
    m = measure(rgba)
    return m.pieces >= 2 or m.fuzzy > FUZZY_LIMIT
