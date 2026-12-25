"""Operations Pillow pures de HayaStudio (aucun acces base ni reseau). SPEC_09 §6."""

from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps, ImageStat

MAX_WORK_SIDE = 2000
FORMAT_SIZES = {"1:1": (1080, 1080), "4:5": (1080, 1350), "9:16": (1080, 1920)}
FILL_RATIO = 0.85
MIN_ALPHA_RATIO = 0.02  # en dessous : detourage juge rate


def parse_hex(color: str, default=(255, 255, 255)) -> tuple[int, int, int]:
    c = (color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except (ValueError, IndexError):
        return default


def load_for_work(fileobj) -> Image.Image:
    """Ouvre, applique l'orientation EXIF, reduit a MAX_WORK_SIDE, renvoie du RGB/RGBA."""
    img = Image.open(fileobj)
    img = ImageOps.exif_transpose(img)
    img.load()
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    if max(img.size) > MAX_WORK_SIDE:
        img.thumbnail((MAX_WORK_SIDE, MAX_WORK_SIDE), Image.LANCZOS)
    return img


def alpha_ratio(rgba: Image.Image) -> float:
    a = rgba.getchannel("A")
    hist = a.point(lambda v: 255 if v > 24 else 0).histogram()
    return hist[255] / float(a.size[0] * a.size[1] or 1)


def enhance(img: Image.Image) -> Image.Image:
    """Luminosite / contraste / nettete moderes (bouton « Ameliorer »), sans changer les couleurs.

    Pas d'autocontraste : il etire chaque canal separement (un cuir noir virait au bleu) et eclaircit
    un produit sombre jusqu'au gris. Le contraste pivote sur la luminosite moyenne du seul produit :
    les pixels transparents du detourage ne comptent pas.
    """
    rgb = ImageEnhance.Brightness(img.convert("RGB")).enhance(1.05)
    mask = img.getchannel("A").point(lambda v: 255 if v > 24 else 0) if img.mode == "RGBA" else None
    if mask is not None and not mask.getbbox():
        mask = None
    mean = int(ImageStat.Stat(rgb.convert("L"), mask).mean[0] + 0.5)
    rgb = Image.blend(Image.new("RGB", rgb.size, (mean, mean, mean)), rgb, 1.08)
    rgb = ImageEnhance.Sharpness(rgb).enhance(1.25)
    if img.mode == "RGBA":
        rgb.putalpha(img.getchannel("A"))
    return rgb


def _shadow(product: Image.Image, canvas_size, pos) -> Image.Image:
    """Ellipse floue sous le produit (calque RGBA de la taille du cadre)."""
    cw, ch = canvas_size
    pw, ph = product.size
    layer = Image.new("L", canvas_size, 0)
    ew, eh = int(pw * 0.7), max(int(ph * 0.07), 8)
    ex = pos[0] + (pw - ew) // 2
    ey = min(pos[1] + ph - eh // 2, ch - eh - 2)
    from PIL import ImageDraw

    ImageDraw.Draw(layer).ellipse((ex, ey, ex + ew, ey + eh), fill=110)
    layer = layer.filter(ImageFilter.GaussianBlur(max(eh // 2, 4)))
    black = Image.new("RGBA", canvas_size, (0, 0, 0, 255))
    black.putalpha(layer)
    return black


def compose(
    subject: Image.Image,
    *,
    fmt: str = "1:1",
    background: tuple[int, int, int] = (255, 255, 255),
    shadow: bool = False,
) -> Image.Image:
    """Place `subject` (RGBA, recadre sur sa zone utile) centre sur le fond, au format voulu."""
    size = FORMAT_SIZES[fmt]
    subject = subject.convert("RGBA")
    bbox = subject.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if bbox:
        subject = subject.crop(bbox)
    sw, sh = subject.size
    scale = min(size[0] * FILL_RATIO / sw, size[1] * FILL_RATIO / sh)
    new = (max(int(sw * scale), 1), max(int(sh * scale), 1))
    subject = subject.resize(new, Image.LANCZOS)
    canvas = Image.new("RGBA", size, background + (255,))
    pos = ((size[0] - new[0]) // 2, (size[1] - new[1]) // 2)
    if shadow:
        canvas = Image.alpha_composite(canvas, _shadow(subject, size, pos))
    canvas.alpha_composite(subject, pos)
    return canvas.convert("RGB")


def opaque(img: Image.Image) -> Image.Image:
    """Repli : l'original devient un sujet plein cadre (alpha 255)."""
    rgba = img.convert("RGBA")
    rgba.putalpha(Image.new("L", rgba.size, 255))
    return rgba


def encode(img: Image.Image, kind: str = "webp", quality: int = 85) -> bytes:
    buf = io.BytesIO()
    if kind == "jpg":
        img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
    else:
        img.convert("RGB").save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue()


def images_differ(a: Image.Image, b: Image.Image) -> bool:
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is not None
