"""Tarjetas propias (1080x1350, blanco y negro) para cada noticia: redes sociales y vista previa.

Se guardan en tarjetas/<slug>.jpg (caché, versionada en git) y generate.py las copia a docs/tarjetas/.
Si Pillow no está instalado, no hace nada.
"""
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIR = ROOT / "tarjetas"
W, H, M = 1080, 1350, 80
VERSION = "2"  # súbelo para regenerar todas

FUENTES = {
    "bold": ["/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", "C:/Windows/Fonts/georgiab.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"],
    "reg": ["/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", "C:/Windows/Fonts/georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"],
    "sans": ["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def _font(tipo, size):
    from PIL import ImageFont
    for p in FUENTES[tipo]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def _lineas(d, texto, font, ancho):
    out, cur = [], ""
    for w in texto.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= ancho or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out


def _ajusta(d, texto, tipo, ancho, alto, grande, pequeno, interlinea):
    """Mayor tamaño de letra con el que el texto cabe en la caja."""
    for size in range(grande, pequeno - 1, -4):
        f = _font(tipo, size)
        ls = _lineas(d, texto, f, ancho)
        if len(ls) * size * interlinea <= alto:
            return f, ls, size
    f = _font(tipo, pequeno)
    ls = _lineas(d, texto, f, ancho)
    n = max(1, int(alto // (pequeno * interlinea)))
    if len(ls) > n:
        ls = ls[:n]
        ls[-1] = ls[-1].rstrip(".,;: ") + "…"
    return f, ls, pequeno


def tarjeta(art, seccion=""):
    """Crea (si falta) la tarjeta de la noticia y devuelve su ruta, o None si no hay Pillow."""
    out = DIR / f"{art['slug']}.jpg"
    marca = DIR / f".{art['slug']}.v"
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return out if out.exists() else None
    if out.exists() and marca.exists() and marca.read_text() == VERSION:
        return out
    DIR.mkdir(exist_ok=True)
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    ink = (17, 17, 17)
    # cabecera de periódico
    f = _font("bold", 86)
    t = "Diario Semilla"
    d.text(((W - d.textlength(t, font=f)) / 2, 70), t, font=f, fill=ink)
    d.line([(M, 190), (W - M, 190)], fill=ink, width=4)
    d.line([(M, 199), (W - M, 199)], fill=ink, width=2)
    try:
        fe = dt.datetime.fromisoformat(art.get("publicado") or art.get("when"))
        fecha = f"{fe.day} de {MESES[fe.month - 1]} de {fe.year}"
    except Exception:
        fecha = ""
    fs = _font("sans", 26)
    izq = (seccion or "Startups").upper()
    d.text((M, 222), izq, font=fs, fill=ink)
    d.text((W - M - d.textlength(fecha.upper(), font=fs), 222), fecha.upper(), font=fs, fill=ink)
    d.line([(M, 270), (W - M, 270)], fill=ink, width=1)
    # titular
    y = 320
    ft, ls, size = _ajusta(d, art["titulo"], "bold", W - 2 * M, 560, 92, 52, 1.15)
    for l in ls:
        d.text((M, y), l, font=ft, fill=ink)
        y += int(size * 1.15)
    # entradilla
    y += 40
    d.line([(M, y), (M + 120, y)], fill=ink, width=6)
    y += 40
    fr, ls, size = _ajusta(d, art.get("entradilla", ""), "reg", W - 2 * M, H - 190 - y, 44, 32, 1.35)
    for l in ls:
        d.text((M, y), l, font=fr, fill=(60, 60, 60))
        y += int(size * 1.35)
    # pie
    d.line([(M, H - 140), (W - M, H - 140)], fill=ink, width=2)
    fp = _font("sans", 34)
    t = "diariosemilla.es"
    d.text(((W - d.textlength(t, font=fp)) / 2, H - 110), t, font=fp, fill=ink)
    im.save(out, "JPEG", quality=88, optimize=True, progressive=True)
    horizontal(art, seccion, fecha).save(DIR / f"{art['slug']}-h.jpg", "JPEG", quality=88, optimize=True, progressive=True)
    marca.write_text(VERSION)
    return out


def horizontal(art, seccion, fecha):
    """Versión 1200x630 para vistas previas de enlaces (Bluesky, Facebook, WhatsApp...)."""
    from PIL import Image, ImageDraw
    w, h, m = 1200, 630, 60
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    ink = (17, 17, 17)
    f = _font("bold", 52)
    d.text((m, 34), "Diario Semilla", font=f, fill=ink)
    fs = _font("sans", 22)
    t = f"{(seccion or 'Startups').upper()} · {fecha.upper()}"
    d.text((w - m - d.textlength(t, font=fs), 56), t, font=fs, fill=ink)
    d.line([(m, 112), (w - m, 112)], fill=ink, width=4)
    d.line([(m, 120), (w - m, 120)], fill=ink, width=2)
    ft, ls, size = _ajusta(d, art["titulo"], "bold", w - 2 * m, 380, 76, 40, 1.15)
    y = 150 + (380 - len(ls) * int(size * 1.15)) // 2
    for l in ls:
        d.text((m, y), l, font=ft, fill=ink)
        y += int(size * 1.15)
    d.line([(m, h - 80), (w - m, h - 80)], fill=ink, width=2)
    fp = _font("sans", 26)
    d.text((m, h - 60), "diariosemilla.es", font=fp, fill=ink)
    return im
