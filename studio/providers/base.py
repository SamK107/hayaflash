"""Interface d'un fournisseur de detourage (SPEC_09 §4). V1 : local seulement."""

from __future__ import annotations

from typing import Protocol

from PIL import Image


class CutoutError(Exception):
    """Le detourage n'a pas pu etre fait (l'original sera conserve)."""


class CutoutProvider(Protocol):
    name: str

    def cutout(self, image: Image.Image) -> Image.Image:
        """Renvoie la meme image en RGBA, fond transparent."""
        ...
