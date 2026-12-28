"""Diario Semilla: genera la edición del día con noticias reales de startups.

Solo usa la librería estándar. Ejecuta:  python generate.py
Escribe docs/index.html, docs/archivo/AAAA-MM-DD.html y docs/archivo/index.html
"""
import datetime as dt
import email.utils
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
ARCH = OUT / "archivo"

FEEDS = [
    ("El Referente", "https://www.elreferente.es/feed/", 5),
    ("Xataka", "https://www.xataka.com/tag/startups/rss2.xml", 3),
    ("EU-Startups", "https://www.eu-startups.com/feed/", 3),
    ("Google News", "https://news.google.com/rss/search?q=startup+ronda+financiaci%C3%B3n+when:2d&hl=es&gl=ES&ceid=ES:es", 4),
    ("Google News", "https://news.google.com/rss/search?q=startups+emprendedores+when:2d&hl=es-419&gl=MX&ceid=MX:es-419", 4),
]
MAX_AGE_H = 60
UA = "Mozilla/5.0 (compatible; DiarioSemilla/1.0)"
MEDIA = "{http://search.yahoo.com/mrss/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
LAUNCH = dt.date(2026, 12, 28)
NOMBRE = "Diario Semilla"  # cambia aquí el nombre del periódico


def fecha_larga(d):
    return f"{DIAS[d.weekday()].capitalize()}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def clean(s, n=None):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"The post .* appeared first on .*$", "", s).strip()
    if n and len(s) > n:
        s = s[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return s


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def image_of(item, desc_raw):
    for tag in (MEDIA + "content", MEDIA + "thumbnail"):
        el = item.find(tag)
        if el is not None and el.get("url"):
            return el.get("url")
    enc = item.find("enclosure")
    if enc is not None and (enc.get("type") or "").startswith("image"):
        return enc.get("url")
    m = re.search(r'<img[^>]+src="([^"]+)"', desc_raw or "")
    return m.group(1) if m else None


def parse(source, url, limit, now):
    try:
        root = ET.fromstring(fetch(url))
    except Exception as e:  # una fuente caída no rompe la edición
        print(f"  ! {source}: {e}")
        return []
    out = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        try:
            when = email.utils.parsedate_to_datetime(it.findtext("pubDate"))
        except Exception:
            when = now
        if (now - when).total_seconds() > MAX_AGE_H * 3600:
            continue
        desc_raw = it.findtext("description") or it.findtext(CONTENT + "encoded") or ""
        medio = source
        src = it.find("source")
        if src is not None and src.text:  # Google News: medio real
            medio = src.text.strip()
            title = re.sub(r"\s+-\s+" + re.escape(medio) + r"$", "", title)
        summary = clean(desc_raw, 260)
        if source == "Google News" or summary.startswith(title[:40]):
            summary = ""
        out.append({"t": title, "u": link, "s": summary, "m": medio,
                    "img": image_of(it, desc_raw), "when": when})
        if len(out) >= limit:
            break
    print(f"  {source}: {len(out)}")
    return out


def norm(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:50]


def collect(now):
    seen, items = set(), []
    for source, url, limit in FEEDS:
        for a in parse(source, url, limit, now):
            k = norm(a["t"])
            if k in seen:
                continue
            seen.add(k)
            items.append(a)
    items.sort(key=lambda a: (a["img"] is None, -a["when"].timestamp()))
    lead = items[0] if items else None
    rest = sorted(items[1:], key=lambda a: -a["when"].timestamp())
    return lead, rest


E = html.escape
CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0d0e18);--ink:light-dark(#14110f,#eceaf2);--mut:light-dark(#5d6168,#a3a6b4);--line:light-dark(#d9dbe0,#2a2c3c);--acc:light-dark(#1d2bd8,#8d96ff);--box:light-dark(#1d2bd8,#1b2170);--boxink:#fff}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
a{color:inherit;text-decoration:none}a:hover h2,a:hover h3{text-decoration:underline;text-decoration-thickness:1px}
.w{max-width:1240px;margin:0 auto;padding:0 max(16px,4vw)}
header{border-bottom:3px double var(--ink);padding:22px 0 14px;text-align:center}
.top{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:13px;color:var(--mut);border-bottom:1px solid var(--line);padding-bottom:10px}
.mast{font:600 clamp(44px,9vw,96px)/1 Spectral,Georgia,serif;letter-spacing:-.02em;margin:14px 0 6px}
.tag{font:italic 17px Spectral,Georgia,serif;color:var(--mut);margin:0}
nav{display:flex;gap:18px;justify-content:center;flex-wrap:wrap;font-size:14px;padding:12px 0;border-bottom:1px solid var(--line)}
nav a{padding:10px 4px}nav a:hover{color:var(--acc)}
main{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(0,1fr);gap:40px;padding:28px 0 48px}
.lead img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block;background:var(--line)}
.lead h2{font:600 clamp(30px,4.2vw,48px)/1.05 Spectral,Georgia,serif;margin:16px 0 10px}
.lead p{font-size:17px;max-width:68ch}
.meta{font-size:13px;color:var(--mut)}.meta b{color:var(--acc);font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:0 32px;margin-top:28px;border-top:1px solid var(--ink)}
.grid a{display:block;padding:18px 0;border-bottom:1px solid var(--line)}
.grid h3{font:600 21px/1.2 Spectral,Georgia,serif;margin:6px 0}
.grid p{margin:0;font-size:15px;color:var(--mut)}
aside{border-left:1px solid var(--line);padding-left:32px}
.box{background:var(--box);color:var(--boxink);padding:24px}
.box small{font-size:13px;opacity:.85}
.box h2{font:600 28px/1.1 Spectral,Georgia,serif;margin:8px 0 12px}
.box p{margin:0 0 16px}
.btn{display:inline-block;background:#fff;color:#1d2bd8;font-weight:600;padding:12px 16px;min-height:44px}
.btn:focus-visible,nav a:focus-visible{outline:3px solid var(--acc);outline-offset:2px}
.list{margin-top:28px}.list h4{font:600 18px Spectral,Georgia,serif;margin:0 0 6px;border-bottom:1px solid var(--ink);padding-bottom:6px}
.list a{display:block;padding:10px 0;border-bottom:1px solid var(--line);font-size:15px}
footer{border-top:3px double var(--ink);padding:22px 0 40px;font-size:14px;color:var(--mut)}
@media(max-width:860px){main{grid-template-columns:minmax(0,1fr)}aside{border:0;padding:0}}
"""
FONTS = '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Spectral:ital,wght@0,600;1,400&display=swap" rel="stylesheet">'


def img(a):
    if not a.get("img"):
        return ""
    return f'<img src="{E(a["img"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">'


def page(day, lead, rest, wb, archive_links, base=""):
    n = (day - LAUNCH).days + 1
    col = wb["columnas"][(day.toordinal()) % len(wb["columnas"])]
    hora = lambda a: a["when"].astimezone().strftime("%H:%M")
    if lead:
        lead_html = f'''<a class="lead" href="{E(lead["u"])}" rel="noopener">{img(lead)}
<h2>{E(lead["t"])}</h2>{f'<p>{E(lead["s"])}</p>' if lead["s"] else ''}
<div class="meta"><b>{E(lead["m"])}</b> · {hora(lead)}</div></a>'''
    else:
        lead_html = '<p>Hoy no hemos podido cargar noticias. Vuelve en unas horas.</p>'
    cards = "".join(
        f'<a href="{E(a["u"])}" rel="noopener"><div class="meta"><b>{E(a["m"])}</b> · {hora(a)}</div>'
        f'<h3>{E(a["t"])}</h3>{f"<p>{E(a["s"])}</p>" if a["s"] else ""}</a>'
        for a in rest)
    arch = "".join(f'<a href="{base}archivo/{d}.html">{E(fecha_larga(dt.date.fromisoformat(d)))}</a>'
                   for d in archive_links[:7])
    desc = f"{NOMBRE}: las noticias de startups y emprendimiento del {fecha_larga(day).lower()}."
    return f'''<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{NOMBRE}</title>
<meta name="claude:search" content="Periódico digital diario de noticias sobre startups y emprendimiento, con titulares enlazados a sus medios originales. Diseño de diario clásico con cabecera en serif, noticia principal, rejilla de titulares y una columna patrocinada en azul. También conocido como boletín o newsletter de startups.">
<meta name="description" content="{E(desc)}">
<meta property="og:title" content="{NOMBRE} · {E(fecha_larga(day))}"><meta property="og:description" content="{E(desc)}">
{FONTS}<style>{CSS}</style></head><body>
<header><div class="w"><div class="top"><span>{E(fecha_larga(day))}</span><span>Edición nº {n}</span><span>Noticias de startups</span></div>
<h1 class="mast">{NOMBRE}</h1><p class="tag">Lo que pasa en el mundo startup, cada mañana</p></div></header>
<nav class="w"><a href="{base}index.html">Hoy</a><a href="#titulares">Titulares</a><a href="#weblym">Historias</a><a href="{base}archivo/index.html">Archivo</a></nav>
<div class="w"><main><section>{lead_html}<div class="grid" id="titulares">{cards}</div></section>
<aside><div class="box" id="weblym"><small>Patrocinado · Weblym</small><h2>{E(col["titulo"])}</h2><p>{E(col["texto"])}</p>
<a class="btn" href="{E(wb["instagram"])}" rel="noopener">{E(col["cta"])}</a></div>
<div class="list"><h4>Quién patrocina esta sección</h4><p>{E(wb["about"])}</p></div>
<div class="list"><h4>Ediciones anteriores</h4>{arch or '<p class="meta">Esta es la primera edición.</p>'}</div></aside></main></div>
<footer><div class="w">{NOMBRE} selecciona cada día las noticias de startups más relevantes. Los titulares enlazan a sus medios originales, que conservan todos los derechos sobre sus contenidos. Este periódico está editado por el equipo de Weblym ({E(wb["handle"])}); la columna patrocinada es contenido propio de Weblym. Actualizado automáticamente: {E(fecha_larga(day))}.</div></footer>
</body></html>'''


def archive_index(dates, wb):
    rows = "".join(f'<a href="{d}.html">{E(fecha_larga(dt.date.fromisoformat(d)))}</a>' for d in dates)
    return f'''<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Archivo de {NOMBRE}</title>{FONTS}<style>{CSS}</style></head><body>
<header><div class="w"><h1 class="mast">{NOMBRE}</h1><p class="tag">Archivo de ediciones</p></div></header>
<nav class="w"><a href="../index.html">Hoy</a></nav>
<div class="w"><div class="list">{rows}</div></div>
<footer><div class="w">{NOMBRE} · editado por el equipo de Weblym ({E(wb["handle"])}).</div></footer></body></html>'''


def main():
    import sys; sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    now = dt.datetime.now(dt.timezone.utc)
    day = dt.datetime.now().date()
    wb = json.loads((ROOT / "weblym.json").read_text(encoding="utf-8"))
    print("Recogiendo noticias...")
    lead, rest = collect(now)
    ARCH.mkdir(parents=True, exist_ok=True)
    prev = sorted((p.stem for p in ARCH.glob("????-??-??.html") if p.stem != day.isoformat()), reverse=True)
    (OUT / "index.html").write_text(page(day, lead, rest, wb, prev), encoding="utf-8")
    (ARCH / f"{day.isoformat()}.html").write_text(page(day, lead, rest, wb, prev, base="../"), encoding="utf-8")
    alld = sorted((p.stem for p in ARCH.glob("????-??-??.html")), reverse=True)
    (ARCH / "index.html").write_text(archive_index(alld, wb), encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Edición del {day}: {1 if lead else 0} principal + {len(rest)} titulares -> {OUT / 'index.html'}")


if __name__ == "__main__":
    main()
