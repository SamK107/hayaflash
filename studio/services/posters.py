"""Affiches HayaStudio : 5 gabarits en code (Pillow), sans modele en base. SPEC_09 §2."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageChops, ImageDraw, ImageFont

from . import images

FONT_DIR = Path(settings.BASE_DIR) / "static" / "fonts" / "studio"
FONT_FILES = {
    "poppins": ("poppins-bold", "poppins-bold"),
    "inter": ("inter-medium", "inter-bold"),
    "display": ("poppins-black", "poppins-black"),
}
POSTER_SIZES = {"price": (1080, 1350), "promo": (1080, 1350), "flash": (1080, 1350), "new": (1080, 1350), "grid": (1080, 1920)}
BRAND_RGB = (255, 77, 46)  # rouge de marque : meme valeur que --hf-rouge (#FF4D2E) de templates/base.html
INK = (28, 28, 30)
WHITE = (255, 255, 255)


@dataclass
class Brand:
    color: tuple = BRAND_RGB
    font: str = "poppins"
    shop_name: str = ""
    logo: Image.Image | None = None


@dataclass
class PosterData:
    name: str = ""
    price: int | None = None
    old_price: int | None = None
    subtitle: str = ""  # ex. « Samedi 12 déc. à 18 h »
    qr: Image.Image | None = None
    link: str = ""  # adresse ecrite sur l'affiche flash : on ne scanne pas son propre ecran
    items: list = field(default_factory=list)  # planche : [(nom, prix)]


def money(v) -> str:
    return f"{int(v):,}".replace(",", " ") + " FCFA"


def discount_percent(price, old_price) -> int:
    if not price or not old_price or old_price <= price:
        return 0
    return round((old_price - price) * 100 / old_price)


def _font(brand: Brand, size: int, strong: bool = True) -> ImageFont.FreeTypeFont:
    names = FONT_FILES.get(brand.font, FONT_FILES["poppins"])
    return ImageFont.truetype(str(FONT_DIR / f"{names[1 if strong else 0]}.ttf"), size)


def _fit(draw, text, brand, max_w, size, min_size=30, strong=True):
    while size > min_size:
        f = _font(brand, size, strong)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return _font(brand, min_size, strong)


def _wrap(draw, text, font, max_w, max_lines=2) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: max(len(lines[-1]) - 1, 1)].rstrip() + "…"
    return lines


def _on_color(rgb) -> tuple:
    lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    return INK if lum > 170 else WHITE


def _header(canvas, draw, brand, h=120):
    draw.rectangle((0, 0, canvas.width, h), fill=brand.color)
    ink = _on_color(brand.color)
    x = 40
    if brand.logo is not None:
        logo = brand.logo.convert("RGBA")
        logo.thumbnail((h - 30, h - 30))
        canvas.paste(logo, (x, (h - logo.height) // 2), logo)
        x += logo.width + 20
    f = _fit(draw, brand.shop_name or "HayaFlash", brand, canvas.width - x - 40, 54, 28)
    draw.text((x, h // 2), brand.shop_name or "HayaFlash", font=f, fill=ink, anchor="lm")


def _photo(canvas, photo: Image.Image, box, radius=36):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    p = photo.convert("RGB")
    p.thumbnail((w, h), Image.LANCZOS)
    card = Image.new("RGB", (w, h), WHITE)
    card.paste(p, ((w - p.width) // 2, (h - p.height) // 2))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    canvas.paste(card, (x0, y0), mask)


def _pill(draw, xy_center, text, font, bg, fg):
    tw = draw.textlength(text, font=font)
    cx, cy = xy_center
    pad_x, pad_y = 34, 18
    asc, desc = font.getmetrics()
    box = (cx - tw / 2 - pad_x, cy - (asc + desc) / 2 - pad_y, cx + tw / 2 + pad_x, cy + (asc + desc) / 2 + pad_y)
    draw.rounded_rectangle(box, radius=(box[3] - box[1]) / 2, fill=bg)
    draw.text((cx, cy), text, font=font, fill=fg, anchor="mm")
    return box


def _name_and_price(draw, canvas, brand, data, top, with_old=False):
    w = canvas.width
    f = _fit(draw, data.name or " ", brand, w - 120, 64, 36)
    y = top
    for line in _wrap(draw, data.name, f, w - 120):
        draw.text((w // 2, y), line, font=f, fill=INK, anchor="mt")
        y += f.size + 8
    y += 20
    if data.price is not None:
        pf = _font(brand, 76)
        if with_old and data.old_price:
            of = _font(brand, 44, strong=False)
            t = money(data.old_price)
            tw = draw.textlength(t, font=of)
            draw.text((w // 2, y), t, font=of, fill=(120, 120, 120), anchor="mt")
            draw.line((w // 2 - tw / 2, y + 26, w // 2 + tw / 2, y + 26), fill=(120, 120, 120), width=5)
            y += 64
        _pill(draw, (w // 2, y + 50), money(data.price), pf, brand.color, _on_color(brand.color))


def _base(kind, brand):
    size = POSTER_SIZES[kind]
    canvas = Image.new("RGB", size, (250, 249, 246))
    draw = ImageDraw.Draw(canvas)
    _header(canvas, draw, brand)
    return canvas, draw


def render(kind: str, brand: Brand, data: PosterData, photos: list[Image.Image]) -> Image.Image:
    if kind not in POSTER_SIZES:
        raise ValueError("Gabarit inconnu.")
    if not photos:
        raise ValueError("Il faut au moins une photo.")
    return {"price": _price, "promo": _promo, "new": _new, "flash": _flash, "grid": _grid}[kind](brand, data, photos)


def _price(brand, data, photos):
    canvas, draw = _base("price", brand)
    _photo(canvas, photos[0], (90, 170, 990, 920))
    _name_and_price(draw, canvas, brand, data, 960)
    return canvas


def _promo(brand, data, photos):
    canvas, draw = _base("promo", brand)
    _photo(canvas, photos[0], (90, 170, 990, 900))
    pct = discount_percent(data.price, data.old_price)
    if pct:
        _pill(draw, (880, 240), f"-{pct}%", _font(brand, 64), (214, 40, 40), WHITE)
    _name_and_price(draw, canvas, brand, data, 930, with_old=True)
    return canvas


def _new(brand, data, photos):
    canvas, draw = _base("new", brand)
    _photo(canvas, photos[0], (90, 170, 990, 920))
    _pill(draw, (270, 240), "NOUVEAUTÉ", _font(brand, 46), INK, WHITE)
    _name_and_price(draw, canvas, brand, data, 960)
    return canvas


def _trim(photo: Image.Image) -> Image.Image:
    """Rogne les marges blanches d'une photo detouree pour que le produit remplisse le cadre."""
    rgb = photo.convert("RGB")
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, WHITE)).convert("L")
    box = diff.point(lambda v: 255 if v > 18 else 0).getbbox()
    if not box:
        return rgb
    pad = max(rgb.size) // 30
    return rgb.crop((max(box[0] - pad, 0), max(box[1] - pad, 0),
                     min(box[2] + pad, rgb.width), min(box[3] + pad, rgb.height)))


def _break_chars(draw, text, font, max_w, max_lines=3) -> list[str]:
    """Coupe une adresse (sans espaces) en lignes ; une adresse trop longue est abregee."""
    lines, cur = [], ""
    for ch in text:
        if cur and draw.textlength(cur + ch, font=font) > max_w:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + "…"
    return lines


def _flash(brand, data, photos):
    canvas = Image.new("RGB", POSTER_SIZES["flash"], brand.color)
    draw = ImageDraw.Draw(canvas)
    ink = _on_color(brand.color)
    shop = brand.shop_name or "HayaFlash"
    draw.text((540, 62), shop, font=_fit(draw, shop, brand, 960, 46, 26), fill=ink, anchor="mm")
    draw.text((540, 160), "VENTE FLASH", font=_font(brand, 108), fill=ink, anchor="mm")

    box = (50, 225, 1030, 755)
    photo = _trim(photos[0])
    scale = min((box[2] - box[0]) / photo.width, (box[3] - box[1]) / photo.height)
    photo = photo.resize((max(int(photo.width * scale), 1), max(int(photo.height * scale), 1)), Image.LANCZOS)
    _photo(canvas, photo, box)
    pct = discount_percent(data.price, data.old_price)
    if pct:
        _pill(draw, (900, 295), f"-{pct}%", _font(brand, 60), INK, WHITE)

    y = 775
    if data.name:
        nf = _fit(draw, data.name, brand, 960, 48, 28)
        draw.text((540, y), _wrap(draw, data.name, nf, 960, 1)[0], font=nf, fill=ink, anchor="mt")
        y += 68
    if data.price is not None:
        pf = _font(brand, 72)
        if pct:
            of = _font(brand, 42, strong=False)
            old = money(data.old_price)
            half = draw.textlength(old, font=of) / 2
            draw.text((540, y), old, font=of, fill=ink, anchor="mt")
            draw.line((540 - half, y + 25, 540 + half, y + 25), fill=ink, width=3)
            y += 60
        y = int(_pill(draw, (540, y + 70), money(data.price), pf, WHITE, INK)[3]) + 18
    if data.subtitle:
        f = _fit(draw, data.subtitle, brand, 960, 42, 30)
        draw.text((540, y), data.subtitle, font=f, fill=ink, anchor="mt")

    # Bas d'affiche : QR avec une marge de 40 px, puis la consigne et l'adresse ecrite.
    x = 50
    if data.qr is not None:
        draw.rounded_rectangle((x, 1120, x + 190, 1310), radius=20, fill=WHITE)
        canvas.paste(data.qr.convert("RGB").resize((166, 166), Image.NEAREST), (x + 12, 1132))
        x += 220
    if data.link:
        draw.text((x, 1135), "Scanne ou tape :" if data.qr is not None else "Commande sur :", font=_font(brand, 40), fill=ink)
        lf = _font(brand, 32, strong=False)
        for i, line in enumerate(_break_chars(draw, data.link, lf, 1030 - x)):
            draw.text((x, 1195 + i * 40), line, font=lf, fill=ink)
    elif data.qr is not None:
        draw.text((x, 1215), "Scanne pour commander", font=_font(brand, 44), fill=ink, anchor="lm")
    return canvas


def _grid(brand, data, photos):
    canvas, draw = _base("grid", brand)
    cell_w, cell_h, gap = 480, 640, 40
    for i, photo in enumerate(photos[:4]):
        x = 40 + (i % 2) * (cell_w + gap)
        y = 170 + (i // 2) * (cell_h + 150)
        _photo(canvas, photo, (x, y, x + cell_w, y + cell_h - 120), radius=28)
        name, price = data.items[i] if i < len(data.items) else ("", None)
        f = _fit(draw, name or " ", brand, cell_w, 38, 24)
        draw.text((x + cell_w // 2, y + cell_h - 100), name, font=f, fill=INK, anchor="mt")
        if price is not None:
            _pill(draw, (x + cell_w // 2, y + cell_h - 10), money(price), _font(brand, 38), brand.color, _on_color(brand.color))
    return canvas


def make_qr(url: str) -> Image.Image:
    import qrcode

    qr = qrcode.QRCode(version=None, box_size=8, border=1)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.make_image().convert("RGB")


def export(img: Image.Image, kind: str) -> bytes:
    return images.encode(img, kind)
