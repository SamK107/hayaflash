"""Detourage local avec rembg (ONNX, CPU). Import et modele charges UNE fois par processus."""

from __future__ import annotations

import threading

from django.conf import settings
from PIL import Image

from .base import CutoutError

_lock = threading.Lock()
_sessions: dict[str, object] = {}


def _session(model: str):
    with _lock:
        if model not in _sessions:
            try:
                from rembg import new_session  # import paresseux : absent de l'image web
            except ImportError as exc:  # pragma: no cover
                raise CutoutError("rembg n'est pas installé dans cette image.") from exc
            _sessions[model] = new_session(model)
        return _sessions[model]


class LocalRembgProvider:
    name = "local-rembg"

    def cutout(self, image: Image.Image) -> Image.Image:
        model = getattr(settings, "STUDIO_REMBG_MODEL", "isnet-general-use")
        try:
            from rembg import remove

            out = remove(image.convert("RGB"), session=_session(model))
        except CutoutError:
            raise
        except Exception as exc:
            raise CutoutError(str(exc)[:200]) from exc
        return out.convert("RGBA")


def get_provider():
    return LocalRembgProvider()
