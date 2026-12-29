"""Diario Semilla: periódico diario de noticias de startups (agregador con enlaces a la fuente).

Solo librería estándar.  python generate.py
- Recoge titulares de varias fuentes RSS y los acumula en data/items.json
- Genera docs/: portada, secciones, archivo diario, aviso legal,
  sitemap.xml, robots.txt, feed.xml, 404.html, favicon, manifest, _headers
"""
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
DATA = ROOT / "data" / "items.json"
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
NOMBRE = SITE["nombre"]
URL = os.environ.get("SITE_URL", SITE["url"]).rstrip("/")
LAUNCH = dt.date(2026, 12, 28)
UA = "Mozilla/5.0 (compatible; DiarioSemilla/1.0)"
MEDIA = "{http://search.yahoo.com/mrss/}"
CONTENT = "{http://purl.org/rss/1.0/modules/content/}"
KEEP = 1500          # artículos guardados en el histórico
FRONT_H = 60         # horas que una noticia puede estar en portada
STARTUP_RX = r"startup|emprend|ronda de (financiaci|inversi)|fundador|venture|capital riesgo|unicornio|y combinator|aceleradora|incubadora"

# (fuente, url, máximo, filtrar por palabras clave, antigüedad máxima en días)
GN = "https://news.google.com/rss/search?hl=es&gl=ES&ceid=ES:es&q="
FEEDS = [
    ("El Referente", "https://www.elreferente.es/feed/", 8, False, 3),
    ("EU-Startups", "https://www.eu-startups.com/feed/", 5, False, 3),
    ("Xataka", "https://www.xataka.com/feedburner.xml", 4, True, 3),
    ("Wired", "https://es.wired.com/feed/rss", 3, True, 3),
    ("Expansión", "https://www.expansion.com/rss/emprendedores-empleo.xml", 4, True, 3),
    ("El Español", "https://www.elespanol.com/rss/invertia/", 3, True, 3),
    ("Google News", GN + "startup+ronda+financiaci%C3%B3n+when:2d", 5, False, 3),
    ("Google News", "https://news.google.com/rss/search?q=startups+emprendedores+when:2d&hl=es-419&gl=MX&ceid=MX:es-419", 5, False, 3),
    ("Google News", GN + "joven+emprendedor+startup+when:7d", 4, False, 8),
    ("Google News", GN + "startup+espa%C3%B1ola+when:2d", 6, False, 3),
    ("Google News", GN + "fintech+startup+when:2d", 4, False, 3),
    ("Google News", GN + "startup+inteligencia+artificial+inversi%C3%B3n+when:2d", 5, False, 3),
    ("Google News", GN + "emprendedores+j%C3%B3venes+empresa+when:3d", 4, False, 4),
    ("Google News", GN + "unicornio+startup+when:3d", 3, False, 4),
    ("Google News", GN + "aceleradora+startups+when:3d", 3, False, 4),
    ("Google News", "https://news.google.com/rss/search?q=startup+levanta+millones+when:2d&hl=es-419&gl=US&ceid=US:es-419", 5, False, 3),
    # Cobertura real de otros medios sobre Weblym (se enlaza a la fuente original)
    ("Google News", GN + "weblym", 10, False, 400),
]

TEMAS = [
    ("rondas", "Rondas de financiación", "Rondas de inversión, capital riesgo y startups que levantan dinero.",
     r"ronda|financiaci|levanta|raises|funding|millones|inversi|capital riesgo|seed|serie [abc]"),
    ("inteligencia-artificial", "Inteligencia artificial", "Startups y novedades de inteligencia artificial.",
     r"\bIA\b|\bAI\b|inteligencia artificial|openai|anthropic|chatgpt|\bLLM"),
    ("emprendimiento-joven", "Emprendimiento joven", "Jóvenes emprendedores, premios, universidades y primeras startups.",
     r"joven|jóvenes|universi|estudiante|menor de|premio|weblym|startup ol[eé]|talento"),
    ("internacional", "Internacional", "El ecosistema startup en Europa, Latinoamérica y el resto del mundo.",
     r"europ|latam|latinoam|méxico|argentin|colombia|chile|brasil|estados unidos|silicon|london|berlin|paris|-based"),
]

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
E = html.escape


def fecha_larga(d):
    return f"{DIAS[d.weekday()].capitalize()}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def fecha_corta(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def clean(s, n=None):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(The post|La entrada) .* (appeared first on|se publicó primero en) .*$", "", s).strip()
    if n and len(s) > n:
        s = s[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
    return s


def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def image_of(item, desc_raw):
    for tag in (MEDIA + "content", MEDIA + "thumbnail"):
        for el in item.iter(tag):
            u = el.get("url")
            if u and (el.get("medium") in (None, "image") or re.search(r"\.(jpe?g|png|webp)", u, re.I)):
                return u
    enc = item.find("enclosure")
    if enc is not None and (enc.get("type") or "").startswith("image"):
        return enc.get("url")
    m = re.search(r'<img[^>]+src="([^"]+)"', desc_raw or "")
    return html.unescape(m.group(1)) if m else None


def og_image(url):
    """Busca la imagen og:image de la noticia original (no aplica a Google News)."""
    try:
        page = fetch(url, timeout=8)[:300_000].decode("utf-8", "ignore")
    except Exception:
        return None
    m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)', page) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image', page)
    u = html.unescape(m.group(1)) if m else ""
    return u if u.startswith("http") and not BAD_IMG.search(u) else None


BAD_IMG = re.compile(r"logo|default|placeholder|favicon|avatar|sprite|blank|og-image|share-image|/icons?/", re.I)


def gn_resolve(url):
    """Convierte un enlace de Google News en el enlace real de la noticia."""
    try:
        gid = url.split("/articles/")[1].split("?")[0]
        p = fetch(f"https://news.google.com/articles/{gid}", timeout=10).decode("utf-8", "ignore")
        sg = re.search(r'data-n-a-sg="([^"]+)"', p).group(1)
        ts = re.search(r'data-n-a-ts="([^"]+)"', p).group(1)
        inner = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                                           "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0], gid, int(ts), sg])
        body = ("f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner, None, "generic"]]]))).encode()
        req = urllib.request.Request("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body,
                                     headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        with urllib.request.urlopen(req, timeout=10) as r:
            txt = r.read().decode("utf-8", "ignore")
        real = json.loads(json.loads(txt.split("\n\n")[1])[0][2])[1]
        return real if real.startswith("http") else None
    except Exception:
        return None


def parse(source, url, limit, filt, max_days, now):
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
        if (now - when).total_seconds() > max_days * 86400:
            continue
        desc_raw = it.findtext(CONTENT + "encoded") or it.findtext("description") or ""
        medio = source
        src = it.find("source")
        if src is not None and src.text:  # Google News: el medio real
            medio = src.text.strip()
            title = re.sub(r"\s+-\s+" + re.escape(medio) + r"$", "", title)
        summary = "" if source == "Google News" else clean(desc_raw, 280)
        if summary.startswith(title[:40]):
            summary = ""
        if filt and not re.search(STARTUP_RX, title + " " + summary, re.I):
            continue
        out.append({"t": title, "u": link, "s": summary, "m": medio,
                    "img": image_of(it, desc_raw), "when": when.astimezone(dt.timezone.utc).isoformat()})
        if len(out) >= limit:
            break
    print(f"  {source}: {len(out)}")
    return out


def key(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())[:60]


def temas_de(a):
    txt = a["t"] + " " + a["s"]
    ts = [slug for slug, _, _, rx in TEMAS if re.search(rx, txt, re.I)]
    if a["m"] == "EU-Startups" and "internacional" not in ts:
        ts.append("internacional")
    return ts


def collect(now):
    store = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else []
    seen = {key(a["t"]) for a in store}
    new = 0
    for args in FEEDS:
        for a in parse(*args, now):
            if key(a["t"]) in seen:
                continue
            seen.add(key(a["t"]))
            a["id"] = hashlib.sha1(a["u"].encode()).hexdigest()[:10]
            store.append(a)
            new += 1
    tries = 0  # enlaces de Google News -> noticia real
    for a in store:
        if "news.google.com" in a["u"] and not a.get("gn_tried") and tries < 40:
            a["gn_tried"] = True
            real = gn_resolve(a["u"])
            if real:
                a["u"] = real
            tries += 1
    tries = 0  # imágenes que faltan: og:image de la web original
    for a in store:
        if a.get("img") and BAD_IMG.search(a["img"]):
            a["img"] = None
        if not a.get("img") and "news.google.com" not in a["u"] and not a.get("img_tried") and tries < 40:
            a["img"] = og_image(a["u"])
            a["img_tried"] = True
            tries += 1
    for a in store:
        a["temas"] = temas_de(a)
    store.sort(key=lambda a: a["when"], reverse=True)
    store = store[:KEEP]
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(store, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"  nuevas: {new}, histórico: {len(store)}")
    return store


# ---------- HTML ----------
def pic(a, cls=""):
    """Foto real de la noticia; si no hay, nada (titular solo, como en prensa)."""
    if not a.get("img"):
        return ""
    return (f'<div class="pic {cls}"><img src="{E(a["img"])}" alt="{E(a["t"])}" loading="lazy" decoding="async" '
            f'referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></div>')


CSS = """.share{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:22px 0;font:14px var(--sans,Arial),sans-serif}.share a,.share button{border:1px solid currentColor;padding:6px 12px;text-decoration:none;color:inherit;background:none;font:inherit;cursor:pointer}.share a:hover,.share button:hover{background:var(--ink,#111);color:var(--bg,#fff)}
:root{color-scheme:light;--bg:#fff;--ink:#111;--mut:#555;--line:#cfcfcf;--soft:#f2f2f2}
:root[data-theme=dark]{color-scheme:dark;--bg:#111;--ink:#f2f2f2;--mut:#a8a8a8;--line:#3a3a3a;--soft:#1c1c1c}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 Georgia,'Times New Roman',serif;overflow-x:clip}
a{color:inherit;text-decoration:none}a:hover h2,a:hover h3,a:hover .t{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}
a:focus-visible,button:focus-visible{outline:3px solid var(--ink);outline-offset:2px}
.w{max-width:1240px;margin:0 auto;padding:0 max(16px,4vw)}
.sans{font-family:'Libre Franklin',Arial,sans-serif}
header{text-align:center;padding:14px 0 0}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;font:13px 'Libre Franklin',Arial,sans-serif;color:var(--mut)}
#tema{font:600 13px 'Libre Franklin',Arial,sans-serif;color:var(--ink);background:none;border:1px solid var(--ink);padding:0 14px;min-height:44px;cursor:pointer}
.mast{font:700 clamp(46px,10vw,108px)/1 'Playfair Display',Georgia,serif;letter-spacing:-.01em;margin:10px 0 4px}
.tag{font:italic 16px Georgia,serif;color:var(--mut);margin:0 0 12px}
.rule{border-top:1px solid var(--ink);border-bottom:3px solid var(--ink);height:6px}
.dl{display:flex;justify-content:center;gap:24px;flex-wrap:wrap;font:13px 'Libre Franklin',Arial,sans-serif;padding:6px 0;border-bottom:1px solid var(--ink)}
nav.sec{display:flex;gap:4px 22px;justify-content:center;flex-wrap:wrap;font:600 14px 'Libre Franklin',Arial,sans-serif;border-bottom:1px solid var(--ink)}
nav.sec a{padding:12px 2px;display:inline-block}nav.sec a[aria-current]{text-decoration:underline;text-underline-offset:5px}
main{display:grid;grid-template-columns:minmax(0,2.3fr) minmax(0,1fr);gap:0;padding:24px 0 48px}
main>div{padding-right:32px;border-right:1px solid var(--line)}aside{padding-left:32px}
.pic{position:relative;aspect-ratio:16/9;overflow:hidden;background:var(--soft)}
.pic img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.pic img{filter:grayscale(1) contrast(1.05)}
.lead h2{font:700 clamp(32px,4.4vw,52px)/1.05 'Playfair Display',Georgia,serif;margin:14px 0 10px}
.lead p{font-size:18px;max-width:68ch;margin:0 0 10px}
.meta{font:13px 'Libre Franklin',Arial,sans-serif;color:var(--mut)}.meta b{color:var(--ink);font-weight:600}
.kick{font:600 12px 'Libre Franklin',Arial,sans-serif;text-transform:uppercase;letter-spacing:.06em;margin:0 0 4px}
h1.sec{font:700 clamp(34px,5vw,52px)/1.05 'Playfair Display',Georgia,serif;margin:0 0 6px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));margin-top:26px;border-top:3px solid var(--ink)}
.grid article{padding:18px 0;border-bottom:1px solid var(--line)}
.grid article a{display:block}
.grid h3{font:700 21px/1.2 'Playfair Display',Georgia,serif;margin:10px 0 6px}
.grid p{margin:0 0 6px;font-size:15px;color:var(--mut)}
@media(min-width:560px){.grid{gap:0 28px}}
aside section{margin-bottom:32px}
aside h2{font:700 13px 'Libre Franklin',Arial,sans-serif;text-transform:uppercase;letter-spacing:.06em;margin:0;border-top:3px solid var(--ink);padding:8px 0}
aside li a{display:flex;gap:12px;padding:12px 0;border-top:1px solid var(--line);font-size:16px;line-height:1.3}
aside li .pic{flex:0 0 92px;aspect-ratio:1}aside li a:not(:has(.pic)){padding-left:0}
aside ul{list-style:none;margin:0;padding:0}
footer{border-top:3px solid var(--ink);padding:20px 0 40px;font:14px 'Libre Franklin',Arial,sans-serif;color:var(--mut)}
footer nav{display:flex;gap:8px 20px;flex-wrap:wrap}footer nav a{padding:10px 0;color:var(--ink)}
.story .body p{font-size:19px;line-height:1.65;max-width:68ch}.dek{font:italic 21px/1.45 Georgia,serif;margin:6px 0 12px;max-width:62ch}.fig{margin:20px 0}.fig figcaption{margin-top:6px}.src{border-top:1px solid var(--ink);border-bottom:1px solid var(--ink);padding:14px 0;margin:28px 0 12px;font:15px/1.5 'Libre Franklin',Arial,sans-serif;max-width:68ch}.src a{text-decoration:underline}.claves{border:2px solid var(--ink);padding:14px 18px;margin:18px 0 22px;max-width:68ch}.claves h2,.faq h2{font:700 13px/1 'Libre Franklin',Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;margin:0 0 10px}.claves ul{margin:0;padding-left:20px}.claves li{font:16px/1.5 'Libre Franklin',Arial,sans-serif;margin:4px 0}.faq{max-width:68ch;margin:26px 0}.faq h3{font:700 18px/1.35 Georgia,serif;margin:14px 0 4px}.faq p{margin:0;font-size:17px;line-height:1.55}
.nl{border:3px solid var(--ink);padding:18px;margin:0 0 32px}.nl h2{font:700 22px/1.15 'Playfair Display',Georgia,serif;margin:0 0 6px;border:0;padding:0;text-transform:none;letter-spacing:0}
.nl p{margin:0 0 10px;font-size:15px}.nlf{display:flex;flex-wrap:wrap;gap:8px}.nlf input[type=email]{flex:1 1 180px;font:16px Georgia,serif;padding:10px 12px;min-height:44px;border:1px solid var(--ink);background:var(--bg);color:var(--ink)}
.nlf button{font:600 15px 'Libre Franklin',Arial,sans-serif;background:var(--ink);color:var(--bg);border:0;padding:0 18px;min-height:44px;cursor:pointer}
.chk{flex-basis:100%;font:13px 'Libre Franklin',Arial,sans-serif;color:var(--mut)}.chk a{text-decoration:underline}.nlmsg{flex-basis:100%;font:600 14px 'Libre Franklin',Arial,sans-serif;margin:0}
.vh{position:absolute!important;left:-9999px;width:1px;height:1px;overflow:hidden}
.rel{margin:24px 0}.rel h2{font:700 13px 'Libre Franklin',Arial,sans-serif;text-transform:uppercase;letter-spacing:.06em;border-top:3px solid var(--ink);padding-top:8px}.rel ul{margin:0;padding-left:18px}.rel li{margin:8px 0;font-size:17px}.rel a{text-decoration:underline;text-underline-offset:3px}
.prose{max-width:70ch;padding:28px 0 48px}.prose h1{font:700 44px/1.05 'Playfair Display',Georgia,serif}
@media(max-width:860px){main{grid-template-columns:minmax(0,1fr)}main>div{padding:0;border:0}aside{padding:28px 0 0}}
"""
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;600&family=Playfair+Display:wght@700&display=swap" rel="stylesheet">')
THEME_HEAD = "<script>try{if(localStorage.getItem('tema')==='dark')document.documentElement.dataset.theme='dark'}catch(e){}</script>"
THEME_JS = """<script>{const b=document.getElementById('tema'),r=document.documentElement;
const set=d=>{r.dataset.theme=d?'dark':'light';b.textContent=d?'Modo claro':'Modo oscuro';b.setAttribute('aria-pressed',d)};
set(r.dataset.theme==='dark');b.addEventListener('click',()=>{const d=r.dataset.theme!=='dark';set(d);try{localStorage.setItem('tema',d?'dark':'light')}catch(e){}})}</script>"""


def d_of(a):
    return dt.datetime.fromisoformat(a["when"])


def when_txt(a):
    d = d_of(a).astimezone()
    return f'<time datetime="{E(a["when"])}">{E(fecha_corta(d.date()))}, {d.strftime("%H:%M")}</time>'


def head(title, desc, path, image=None, extra_ld=None, noindex=False):
    canon = URL + "/" + path.lstrip("/")
    ld = [{"@context": "https://schema.org", "@type": "NewsMediaOrganization", "name": NOMBRE,
           "url": URL + "/", "logo": URL + "/icon-512.png", "inLanguage": "es",
           "publishingPrinciples": URL + "/politica-editorial/", "correctionsPolicy": URL + "/politica-editorial/#correcciones",
           "ethicsPolicy": URL + "/politica-editorial/", "masthead": URL + "/quienes-somos/", **({"email": SITE["contacto"], "contactPoint": {"@type": "ContactPoint", "contactType": "Redacción", "email": SITE["contacto"]}} if SITE.get("contacto") else {})},
          {"@context": "https://schema.org", "@type": "WebSite", "name": NOMBRE, "url": URL + "/", "inLanguage": "es"}]
    if extra_ld:
        ld.append(extra_ld)
    image = image or (URL + "/og.png")
    og = f'<meta property="og:image" content="{E(image)}"><meta name="twitter:image" content="{E(image)}">'
    return f'''<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{E(canon)}">
<meta name="robots" content="{'noindex,follow' if noindex else 'index,follow,max-image-preview:large,max-snippet:-1'}">
<meta property="og:site_name" content="{E(NOMBRE)}"><meta property="og:locale" content="es_ES"><meta property="og:type" content="website">
<meta property="og:title" content="{E(title)}"><meta property="og:description" content="{E(desc)}"><meta property="og:url" content="{E(canon)}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{E(title)}"><meta name="twitter:description" content="{E(desc)}">{og}
<link rel="alternate" type="application/rss+xml" title="{E(NOMBRE)}" href="{URL}/feed.xml">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/icon-512.png"><link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#111111">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
{THEME_HEAD}{FONTS}<style>{CSS}</style></head><body>'''


def masthead(day, current=""):
    n = (day - LAUNCH).days + 1
    links = [("", "Portada")] + [(f"{s}/", t) for s, t, _, _ in TEMAS] + [("guias/", "Guías"), ("archivo/", "Archivo")]
    nav = "".join(f'<a href="/{p}"{" aria-current=page" if p == current else ""}>{E(t)}</a>' for p, t in links)
    return f'''<header><div class="w"><div class="top"><span>Año I · Edición nº {n}</span>
<button id="tema" type="button" aria-pressed="false">Modo oscuro</button></div>
<div class="mast"><a href="/">{E(NOMBRE)}</a></div><p class="tag">{E(SITE["lema"])}</p>
<div class="rule"></div><div class="dl"><time datetime="{day.isoformat()}">{E(fecha_larga(day))}</time><span>Edición digital</span></div></div></header>
<nav class="sec w" aria-label="Secciones">{nav}</nav>'''


def footer(day):
    links = "".join(f'<a href="/{s}/">{E(t)}</a>' for s, t, _, _ in TEMAS)
    return f'''<footer><div class="w"><nav aria-label="Pie">{links}<a href="/noticias/">Todas las noticias</a><a href="/archivo/">Archivo</a><a href="/feed.xml">RSS</a><a href="/quienes-somos/">Quiénes somos</a><a href="/politica-editorial/">Política editorial</a><a href="/aviso-legal/">Aviso legal</a><a href="/privacidad/">Privacidad</a>{f'<a href="mailto:{E(SITE["contacto"])}">Contacto</a>' if SITE.get("contacto") else ""}</nav>
<p>{E(NOMBRE)} publica cada día noticias de startups y emprendimiento. Cada noticia cita y enlaza el medio en el que se basa. Última actualización: {E(fecha_larga(day))}.</p></div></footer>{THEME_JS}{NL_JS}<script>try{{navigator.sendBeacon('/api/v',JSON.stringify({{p:location.pathname,r:document.referrer}}))}}catch(e){{}}</script></body></html>'''


def nl_box(origen=""):
    """Recuadro de suscripción a la newsletter."""
    return (f'<section class="nl" aria-labelledby="nl-t"><h2 id="nl-t">La newsletter de {E(NOMBRE)}</h2>'
            '<p>Las noticias de startups y emprendimiento más importantes, en tu correo. Gratis.</p>'
            f'<form class="nlf" data-origen="{E(origen)}" novalidate>'
            '<label class="vh" for="nl-email">Correo electrónico</label>'
            '<input id="nl-email" name="email" type="email" autocomplete="email" placeholder="tu@correo.com" required>'
            '<input name="web" tabindex="-1" autocomplete="off" class="vh" aria-hidden="true">'
            '<button type="submit">Suscribirme</button>'
            '<label class="chk"><input type="checkbox" name="consentimiento" required> '
            'Acepto la <a href="/privacidad/">política de privacidad</a>.</label>'
            '<p class="nlmsg" role="status"></p></form></section>')


NL_JS = """<script>{for(const f of document.querySelectorAll('.nlf')){f.addEventListener('submit',async e=>{e.preventDefault();
const m=f.querySelector('.nlmsg'),b=f.querySelector('button');
const d={email:f.email.value,consentimiento:f.consentimiento.checked,web:f.web.value,origen:f.dataset.origen||location.pathname};
if(!d.consentimiento){m.textContent='Marca la casilla de privacidad para continuar.';return}
b.disabled=true;m.textContent='Enviando...';
try{const r=await fetch('/api/suscribir',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(d)});
const j=await r.json();m.textContent=j.ok?(j.ya?'Ya estabas suscrito. ¡Gracias!':'¡Casi listo! Te hemos enviado un correo: pulsa el botón de confirmar (mira también en spam o promociones).'):(j.error||'No se pudo completar.');
if(j.ok)f.reset()}catch(err){m.textContent='No se pudo conectar. Inténtalo de nuevo.'}b.disabled=false})}
for(const c of document.querySelectorAll('.cp')){c.addEventListener('click',async()=>{const u=c.dataset.u;
try{if(navigator.share&&matchMedia('(pointer:coarse)').matches){await navigator.share({title:document.title,url:u});return}
await navigator.clipboard.writeText(u);c.textContent='¡Copiado!'}catch(e){}})}}</script>"""


def kicker(a):
    return next((t for s, t, _, _ in TEMAS if s in a.get("temas", [])), "Startups")


def ext(a):
    return ' rel="noopener" target="_blank"' if a["u"].startswith("http") else ""


def card(a):
    s = f'<p>{E(a["s"])}</p>' if a["s"] else ""
    return (f'<article><a href="{E(a["u"])}"{ext(a)}>{pic(a)}<h3>{E(a["t"])}</h3>{s}'
            f'<div class="meta"><b>{E(a["m"])}</b> · {when_txt(a)}</div></a></article>')


def side_list(title, items):
    if not items:
        return ""
    li = "".join(f'<li><a href="{E(a["u"])}"{ext(a)}>{pic(a)}<span><span class="t">{E(a["t"])}</span>'
                 f'<br><span class="meta"><b>{E(a["m"])}</b></span></span></a></li>' for a in items)
    return f'<section><h2>{E(title)}</h2><ul>{li}</ul></section>'


def abs_url(u):
    return URL + u if u.startswith("/") else u


def itemlist(items, name):
    return {"@context": "https://schema.org", "@type": "ItemList", "name": name,
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": abs_url(a["u"]), "name": a["t"]}
                                for i, a in enumerate(items[:30])]}


def front(day, items, store, path, current="", h1=None, intro=None):
    lead = next((a for a in items if a.get("img")), items[0] if items else None)
    rest = [a for a in items if a is not lead]
    joven = [a for a in store if "emprendimiento-joven" in a["temas"] and a not in items][:6]
    rondas = [a for a in store if "rondas" in a["temas"] and a not in items and a not in joven][:5]
    if h1:
        title, desc = f"{h1} · {NOMBRE}", intro
        top = f'<h1 class="sec">{E(h1)}</h1><p class="meta">{E(intro)}</p>'
    else:
        title = f"{NOMBRE}: noticias de startups y emprendimiento hoy, {fecha_corta(day)}"
        desc = clean(f"Las noticias de startups del {fecha_corta(day)}: " + "; ".join(a["t"] for a in items[:3]), 155)
        top = f'<h1 style="position:absolute;left:-9999px">Noticias de startups del {E(fecha_corta(day))}</h1>'
    if lead:
        s = f'<p>{E(lead["s"])}</p>' if lead["s"] else ""
        lead_html = (f'<article class="lead"><a href="{E(lead["u"])}"{ext(lead)}>{pic(lead)}'
                     f'<h2>{E(lead["t"])}</h2>{s}<div class="meta"><b>{E(lead["m"])}</b> · {when_txt(lead)}</div></a></article>')
    else:
        lead_html = "<p>Todavía no hay noticias en esta sección.</p>"
    return (head(title, desc, path, None, itemlist(items, title)) + masthead(day, current)
            + f'<div class="w"><main><div>{top}<p class="kick">{E(kicker(lead) if lead else "")}</p>{lead_html}'
            + f'<div class="grid">{"".join(card(a) for a in rest)}</div></div>'
            + f'<aside>{nl_box(path)}{side_list("Emprendimiento joven", joven)}{side_list("Últimas rondas", rondas)}{guias_box()}</aside></main></div>' + footer(day))


def as_item(art):
    """Artículo propio -> formato de tarjeta."""
    a = {"t": art["titulo"], "u": f"/noticias/{art['slug']}/", "s": art["entradilla"], "img": art.get("img"),
         "m": f"Con información de {art['fuente']}" if art.get("fuente") else (art.get("firma") or f"Redacción {NOMBRE}"), "when": art.get("publicado") or art["when"], "art": art}
    a["temas"] = temas_de(a)
    return a


def ld_tag(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def article_page(day, a, items):
    art = a["art"]
    path = a["u"]
    pub = art.get("publicado") or art["when"]
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": art["titulo"][:110],
          "description": art["meta"], "datePublished": pub, "dateModified": pub, "inLanguage": "es",
          "mainEntityOfPage": URL + path,
          "author": ({"@type": "Person", "name": art["firma"]} if art.get("firma") else
                     {"@type": "Organization", "name": f"Redacción {NOMBRE}", "url": URL + "/"}),
          "publisher": {"@type": "NewsMediaOrganization", "name": NOMBRE,
                        "logo": {"@type": "ImageObject", "url": URL + "/icon-512.png"}},
          "keywords": ", ".join(art.get("etiquetas", []))}
    if art.get("fuente_url"):
        ld["isBasedOn"] = art["fuente_url"]
    if art.get("claves"):
        ld["abstract"] = " ".join(art["claves"])
    ld["speakable"] = {"@type": "SpeakableSpecification", "cssSelector": [".dek", ".claves"]}
    ld["isAccessibleForFree"] = True
    if art.get("img"):
        ld["image"] = [art["img"]]
    sec = a["temas"][0] if a["temas"] else ""
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Portada", "item": URL + "/"},
        {"@type": "ListItem", "position": 2, "name": kicker(a), "item": URL + "/" + (sec + "/" if sec else "")},
        {"@type": "ListItem", "position": 3, "name": art["titulo"]}]}
    fig = ""
    if art.get("img"):
        fig = (f'<figure class="fig"><div class="pic"><img src="{E(art["img"])}" alt="{E(art["titulo"])}" '
               f'referrerpolicy="no-referrer" onerror="this.closest(\'figure\').remove()"></div>'
               f'<figcaption class="meta">Imagen: {E(art.get("fuente") or NOMBRE)}</figcaption></figure>')
    body = "".join(f"<p>{E(p)}</p>" for p in art["cuerpo"])
    claves_html = ('<section class="claves" aria-label="Claves de la noticia"><h2>Claves</h2><ul>'
                   + "".join(f"<li>{E(c)}</li>" for c in art["claves"]) + "</ul></section>") if art.get("claves") else ""
    faq_html = ('<section class="faq"><h2>Preguntas y respuestas</h2>'
                + "".join(f'<h3>{E(q["p"])}</h3><p>{E(q["r"])}</p>' for q in art["preguntas"]) + "</section>") if art.get("preguntas") else ""
    from articles import slugify as _sl
    tags = " · ".join(f'<a href="/tema/{_sl(t)}/" style="text-decoration:underline">{E(t)}</a>' for t in art.get("etiquetas", []))
    tags_html = f'<p class="meta">Temas: {tags}</p>' if tags else ""
    rel = [x for x in items if x is not a and set(x["temas"]) & set(a["temas"])][:4] or [x for x in items if x is not a][:4]
    latest = [x for x in items if x is not a and x not in rel][:6]
    txt = (art["titulo"] + " " + " ".join(art["cuerpo"])).lower()
    gmap = [("business angel", "que-es-un-business-angel-como-encontrarlo"), ("valoraci", "como-se-valora-una-startup-metodos"),
            ("ronda", "fases-financiacion-startup-pre-seed-seed-serie-a"), ("serie a", "fases-financiacion-startup-pre-seed-seed-serie-a"),
            ("pitch", "como-hacer-un-pitch-deck-startup"), ("enisa", "como-crear-una-startup-en-espana-pasos"),
            ("emprend", "como-crear-una-startup-en-espana-pasos")]
    gs = {x["slug"]: x for x in load_guias()}
    gsl = next((sl for k, sl in gmap if k in txt and sl in gs), "glosario-startups-terminos-explicados" if "glosario-startups-terminos-explicados" in gs else None)
    guide_html = (f'<p class="src" style="border-width:1px 0"><b>Para entender mejor esta noticia:</b> '
                  f'<a href="/guias/{gsl}/">{E(gs[gsl]["titulo"])}</a></p>') if gsl else ""
    from urllib.parse import quote as _q
    _u, _t = _q(URL + path, safe=""), _q(art["titulo"], safe="")
    share_html = ('<div class="share" aria-label="Compartir"><b>Compartir:</b> '
                  f'<a href="https://wa.me/?text={_t}%20{_u}" rel="noopener nofollow" target="_blank">WhatsApp</a>'
                  f'<a href="https://www.linkedin.com/sharing/share-offsite/?url={_u}" rel="noopener nofollow" target="_blank">LinkedIn</a>'
                  f'<a href="https://twitter.com/intent/tweet?text={_t}&url={_u}" rel="noopener nofollow" target="_blank">X</a>'
                  f'<a href="https://t.me/share/url?url={_u}&text={_t}" rel="noopener nofollow" target="_blank">Telegram</a>'
                  f'<button type="button" class="cp" data-u="{E(URL + path)}">Copiar enlace</button></div>')
    rel_html = ("<div class=\"rel\"><h2>Noticias relacionadas</h2><ul>"
                + "".join(f'<li><a href="{E(x["u"])}">{E(x["t"])}</a></li>' for x in rel) + "</ul></div>") if rel else ""
    tarj = ROOT / "tarjetas" / f"{art['slug']}-h.jpg"
    top = head(f"{art['titulo']} · {NOMBRE}", art["meta"], path,
               art.get("img") or (f"{URL}/tarjetas/{tarj.name}" if tarj.exists() else None), ld).replace(
        '<meta property="og:type" content="website">', '<meta property="og:type" content="article">')
    meta_art = (f'<meta property="article:published_time" content="{E(pub)}"><meta property="article:modified_time" content="{E(pub)}">'
                f'<meta property="article:section" content="{E(kicker(a))}">'
                + "".join(f'<meta property="article:tag" content="{E(t)}">' for t in art.get("etiquetas", [])))
    top = top.replace("</head>", ld_tag(crumbs) + meta_art + "</head>")
    return (top + masthead(day)
            + f'<div class="w"><main><article class="story"><p class="kick">{E(kicker(a))}</p>'
            + f'<h1 class="sec">{E(art["titulo"])}</h1><p class="dek">{E(art["entradilla"])}</p>'
            + f'<p class="meta">{E(art.get("firma") or "Redacción " + NOMBRE)} · {when_txt(a)}</p>{fig}{claves_html}<div class="body">{body}</div>{faq_html}{share_html}'
            + (f'<div class="src"><b>Fuente:</b> esta noticia se ha elaborado a partir de la información publicada por {E(art["fuente"])}. '
               + f'<a href="{E(art["fuente_url"])}" rel="noopener" target="_blank">Lee la noticia original en {E(art["fuente"])}</a>.'
               + "".join(f' También: <a href="{E(u)}" rel="noopener" target="_blank">{E(n)}</a>.' for n, u in art.get("otras_fuentes", []))
               + '</div>' if art.get("fuente_url") else
               f'<div class="src">Noticia elaborada por la redacción de {E(NOMBRE)}.</div>')
            + f'{tags_html}{guide_html}{rel_html}{nl_box(path)}</article><aside>{side_list("Últimas noticias", latest)}{guias_box()}</aside></main></div>' + footer(day))


def load_guias():
    f = ROOT / "data" / "guias.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def guias_box():
    gs = load_guias()
    if not gs:
        return ""
    li = "".join(f'<li><a href="/guias/{E(g["slug"])}/"><span class="t">{E(g["titulo"])}</span></a></li>' for g in gs)
    return f'<section><h2>Guías</h2><ul>{li}</ul></section>'


def guide_page(day, g, items):
    path = f"/guias/{g['slug']}/"
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": g["titulo"][:110], "description": g["meta"],
          "datePublished": g["actualizado"], "dateModified": g["actualizado"], "inLanguage": "es", "mainEntityOfPage": URL + path,
          "author": {"@type": "Organization", "name": f"Redacción {NOMBRE}", "url": URL + "/quienes-somos/"},
          "publisher": {"@type": "NewsMediaOrganization", "name": NOMBRE, "logo": {"@type": "ImageObject", "url": URL + "/icon-512.png"}}}
    toc = "".join(f'<li><a href="#s{i}">{E(t)}</a></li>' for i, (t, _) in enumerate(g["secciones"]))
    body = "".join(f'<h2 id="s{i}">{E(t)}</h2>' + "".join(f"<p>{E(x)}</p>" for x in ps) for i, (t, ps) in enumerate(g["secciones"]))
    others = [x for x in load_guias() if x["slug"] != g["slug"]]
    more = "".join(f'<li><a href="/guias/{E(x["slug"])}/">{E(x["titulo"])}</a></li>' for x in others)
    return (head(f"{g['titulo']} · {NOMBRE}", g["meta"], path, None, ld) + masthead(day, "guias/")
            + f'<div class="w"><main><article class="story"><p class="kick">Guía</p><h1 class="sec">{E(g["titulo"])}</h1>'
            + f'<p class="dek">{E(g["entradilla"])}</p><p class="meta">Redacción {E(NOMBRE)} · Actualizada el {E(fecha_corta(dt.date.fromisoformat(g["actualizado"])))}</p>'
            + f'<div class="rel"><h2>En esta guía</h2><ul>{toc}</ul></div><div class="body">{body}</div>'
            + (f'<div class="rel"><h2>Más guías</h2><ul>{more}</ul></div>' if more else "")
            + f'{nl_box(path)}</article><aside>{side_list("Últimas noticias", items[:6])}</aside></main></div>' + footer(day))


def write(path, text):
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    now = dt.datetime.now(dt.timezone.utc)
    day = dt.datetime.now().date()
    import shutil
    shutil.rmtree(OUT, ignore_errors=True)  # se regenera entera: así desaparecen páginas retiradas
    import articles
    if os.environ.get("SOLO_WEB"):  # reconstrucción rápida (noticias del panel): sin buscar ni redactar
        print("Solo reconstruir la web")
        store = json.loads(DATA.read_text(encoding="utf-8"))
        arts = articles.load()
    else:
        print("Recogiendo noticias...")
        store = collect(now)
        arts = articles.run(store)
    DATA.write_text(json.dumps(store, ensure_ascii=False, indent=0), encoding="utf-8")
    manual_f = ROOT / "data" / "manual.json"
    try:
        manual = json.loads(fetch(URL + "/api/manual").decode("utf-8"))
        manual_f.write_text(json.dumps(manual, ensure_ascii=False, indent=0), encoding="utf-8")
    except Exception as e:
        print(f"  ! no se pudieron leer las noticias del panel: {e}")
        manual = json.loads(manual_f.read_text(encoding="utf-8")) if manual_f.exists() else []
    slugs_m = {m["slug"] for m in manual}
    arts = [a for a in arts if a["slug"] not in slugs_m] + manual
    print(f"  Noticias del panel: {len(manual)}")
    excl = [t.lower() for t in SITE.get("excluir", [])]
    visible = [x for x in arts if not any(t in json.dumps(x, ensure_ascii=False).lower() for t in excl)]
    items = sorted((as_item(x) for x in visible), key=lambda a: a["when"], reverse=True)
    store = items  # la web solo muestra artículos propios
    recent = [a for a in items if (now - d_of(a)).total_seconds() < FRONT_H * 3600][:24]
    if len(recent) < 8:
        recent = items[:24]
    # tarjetas propias para redes + lista para el bot de redes sociales (social.py)
    import tarjetas
    nombres_t = {slug: t for slug, t, _, _ in TEMAS}
    social = []
    for a in items[:300]:
        art = a["art"]
        sec = nombres_t.get(a["temas"][0], "Startups") if a["temas"] else "Startups"
        try:
            p = tarjetas.tarjeta(art, sec)
        except Exception as e:
            print(f"  ! tarjeta {art['slug']}: {e}")
            p = None
        if p:
            (OUT / "tarjetas").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, OUT / "tarjetas" / p.name)
            ph = p.with_name(p.stem + "-h.jpg")
            if ph.exists():
                shutil.copyfile(ph, OUT / "tarjetas" / ph.name)
        social.append({"slug": art["slug"], "titulo": art["titulo"], "entradilla": art["entradilla"],
                       "url": URL + a["u"], "etiquetas": art.get("etiquetas", []), "seccion": sec,
                       "publicado": a["when"], "tarjeta": f"{URL}/tarjetas/{p.name}" if p else None,
                       "tarjeta_h": f"{URL}/tarjetas/{p.stem}-h.jpg" if p and p.with_name(p.stem + "-h.jpg").exists() else None})
    write("social.json", json.dumps(social, ensure_ascii=False))

    for a in items:
        write(a["u"].strip("/") + "/index.html", article_page(day, a, items))


    write("index.html", front(day, recent, store, "/"))
    by_day = {}
    for a in items:
        by_day.setdefault(d_of(a).astimezone().date().isoformat(), []).append(a)
    for dstr, its in by_day.items():
        dd = dt.date.fromisoformat(dstr)
        write(f"archivo/{dstr}/index.html",
              front(day, its, store, f"/archivo/{dstr}/", h1=f"Noticias de startups del {fecha_corta(dd)}",
                    intro=f"Edición del {fecha_larga(dd).lower()}: las noticias de startups y emprendimiento publicadas ese día."))
    for slug, t, intro, _ in TEMAS:
        its = [a for a in store if slug in a["temas"]][:30]
        write(f"{slug}/index.html", front(day, its, store, f"/{slug}/", current=f"{slug}/", h1=t, intro=intro))
    import articles as _a
    tags = {}
    for a in items:
        for tg in a["art"].get("etiquetas", []):
            tags.setdefault(_a.slugify(tg), [tg, []])[1].append(a)
    for ts, (tname, its) in tags.items():
        html_ = front(day, its[:40], store, f"/tema/{ts}/", h1=tname, intro=f"Todas las noticias de {NOMBRE} sobre {tname}.")
        if len(its) < 2:
            html_ = html_.replace("index,follow,max-image-preview:large,max-snippet:-1", "noindex,follow", 1)
        write(f"tema/{ts}/index.html", html_)
    tag_urls = [(f"/tema/{ts}/", "daily", "0.6") for ts, (_, its) in tags.items() if len(its) >= 2]

    days = sorted(by_day, reverse=True)
    rows = "".join(f'<li><a href="/archivo/{d}/"><span class="t">{E(fecha_larga(dt.date.fromisoformat(d)))}</span></a></li>' for d in days)
    write("archivo/index.html", head(f"Archivo de ediciones · {NOMBRE}", f"Todas las ediciones diarias de {NOMBRE}.", "/archivo/")
          + masthead(day, "archivo/") + f'<div class="w prose"><h1>Archivo</h1><aside style="padding:0"><ul>{rows}</ul></aside></div>' + footer(day))

    guias = load_guias()
    for g in guias:
        write(f"guias/{g['slug']}/index.html", guide_page(day, g, items))
    gl = "".join(f'<li><a href="/guias/{E(g["slug"])}/"><span><span class="t">{E(g["titulo"])}</span><br><span class="meta">{E(g["entradilla"])}</span></span></a></li>' for g in guias)
    write("guias/index.html", head(f"Guías para emprendedores · {NOMBRE}", "Guías prácticas sobre startups: financiación, términos clave y cómo crear una empresa emergente en España.", "/guias/")
          + masthead(day, "guias/") + f'<div class="w prose"><h1>Guías para emprendedores</h1><p>Explicaciones claras sobre cómo funciona el mundo startup.</p><aside style="padding:0"><ul>{gl}</ul></aside></div>' + footer(day))
    guide_urls = [("/guias/", "weekly", "0.7")] + [(f"/guias/{g['slug']}/", "monthly", "0.8") for g in guias]

    PER = 40
    pages = [items[i:i + PER] for i in range(0, len(items), PER)] or [[]]
    all_urls = []
    for n, chunk in enumerate(pages, 1):
        path = "/noticias/" if n == 1 else f"/noticias/pagina/{n}/"
        all_urls.append(path)
        rows = "".join(f'<li><a href="{E(a["u"])}"><span><span class="t">{E(a["t"])}</span><br>'
                       f'<span class="meta">{when_txt(a)} · {E(a["m"])}</span></span></a></li>' for a in chunk)
        nav = ""
        if n > 1:
            prev = "/noticias/" if n == 2 else f"/noticias/pagina/{n - 1}/"
            nav += f'<a href="{prev}" rel="prev">← Más recientes</a> '
        if n < len(pages):
            nav += f'<a href="/noticias/pagina/{n + 1}/" rel="next">Más antiguas →</a>'
        t = f"Todas las noticias de startups" + (f" (página {n})" if n > 1 else "")
        write(path.strip("/") + "/index.html",
              head(f"{t} · {NOMBRE}", f"Todas las noticias de startups y emprendimiento publicadas en {NOMBRE}" + (f", página {n}." if n > 1 else "."), path,
                   None, itemlist(chunk, t))
              + masthead(day) + f'<div class="w prose"><h1>{E(t)}</h1><aside style="padding:0"><ul>{rows}</ul></aside>'
              + f'<p class="meta" style="margin-top:20px;font-size:16px">{nav}</p></div>' + footer(day))

    pend = "Pendiente de completar"
    write("aviso-legal/index.html", head(f"Aviso legal · {NOMBRE}", f"Aviso legal de {NOMBRE}.", "/aviso-legal/", noindex=True)
          + masthead(day) + f'''<div class="w prose"><h1>Aviso legal</h1>
<p><b>Responsable del sitio:</b> {E(SITE.get("responsable") or pend)}<br><b>Contacto:</b> {E(SITE.get("contacto") or pend)}<br><b>Domicilio:</b> {E(SITE.get("domicilio") or pend)}</p>
<h2>Contenidos</h2><p>Las noticias de {E(NOMBRE)} se redactan a partir de informaciones publicadas por otros medios, que se citan y enlazan al final de cada pieza. Las imágenes pertenecen a los medios indicados en su pie. Si eres titular de un contenido y quieres que lo retiremos, escríbenos.</p>
<h2>Cookies</h2><p>Este sitio no usa cookies. Solo guarda en tu navegador si prefieres el modo claro u oscuro.</p></div>''' + footer(day))

    pend = "Pendiente de completar"
    write("privacidad/index.html", head(f"Política de privacidad · {NOMBRE}", f"Política de privacidad de {NOMBRE}.", "/privacidad/", noindex=True)
          + masthead(day) + f'''<div class="w prose"><h1>Política de privacidad</h1>
<p><b>Responsable del tratamiento:</b> {E(SITE.get("responsable") or pend)}. <b>Contacto:</b> {E(SITE.get("contacto") or pend)}.</p>
<h2>Qué datos tratamos y para qué</h2><p>Si te suscribes a la newsletter, guardamos tu correo electrónico, la fecha de alta y la página desde la que te suscribiste, con la única finalidad de enviarte la newsletter de {E(NOMBRE)}.</p>
<h2>Base legal</h2><p>Tu consentimiento, que das al marcar la casilla del formulario. Puedes retirarlo cuando quieras.</p>
<h2>Cuánto tiempo los guardamos</h2><p>Hasta que te des de baja. Cada envío incluirá un enlace para darte de baja, y también puedes pedirlo escribiendo al contacto indicado.</p>
<h2>Con quién se comparten</h2><p>Con nadie para fines comerciales. Los datos se alojan en Cloudflare, proveedor de alojamiento de esta web, y en el servicio de envío de correos que se utilice.</p>
<h2>Tus derechos</h2><p>Puedes acceder, rectificar, suprimir u oponerte al tratamiento de tus datos escribiendo al contacto indicado. También puedes reclamar ante la Agencia Española de Protección de Datos (aepd.es).</p>
<h2>Cookies</h2><p>Esta web no usa cookies. Solo guarda en tu navegador si prefieres el modo claro u oscuro.</p></div>''' + footer(day))

    write("quienes-somos/index.html", head(f"Quiénes somos · {NOMBRE}", f"Qué es {NOMBRE}, de qué escribe y cómo contactar con la redacción.", "/quienes-somos/")
          + masthead(day) + f'''<div class="w prose"><h1>Quiénes somos</h1>
<p>{E(NOMBRE)} es un diario digital dedicado a las startups y al emprendimiento. Cada día publicamos noticias sobre rondas de financiación, nuevas empresas, inteligencia artificial, ecosistemas emprendedores de España, Europa y Latinoamérica, y sobre jóvenes que montan su primera empresa.</p>
<p>Nuestro objetivo es que cualquier persona interesada en el mundo startup pueda ponerse al día en pocos minutos, con noticias claras y siempre enlazadas a su fuente.</p>
<h2>Secciones</h2><p>{" · ".join(f'<a href="/{s}/">{E(t)}</a>' for s, t, _, _ in TEMAS)} · <a href="/noticias/">Todas las noticias</a></p>
<h2>Contacto</h2><p>Para correcciones, sugerencias o enviarnos una noticia: <a href="mailto:{E(SITE.get("contacto") or "")}">{E(SITE.get("contacto") or "Pendiente de completar")}</a>.</p>
<p>Lee también nuestra <a href="/politica-editorial/">política editorial</a>.</p></div>''' + footer(day))
    write("politica-editorial/index.html", head(f"Política editorial · {NOMBRE}", f"Cómo elabora {NOMBRE} sus noticias, cómo cita las fuentes y cómo corrige errores.", "/politica-editorial/")
          + masthead(day) + f'''<div class="w prose"><h1>Política editorial</h1>
<h2>Cómo elaboramos las noticias</h2><p>Las noticias de {E(NOMBRE)} se elaboran a partir de informaciones publicadas por otros medios de comunicación. Para redactarlas usamos herramientas de inteligencia artificial con instrucciones estrictas: contar solo los hechos que recoge la fuente, no inventar datos ni declaraciones y escribir con un tono informativo y neutral.</p>
<h2>Fuentes</h2><p>Cada noticia indica al final el medio en el que se basa y enlaza a la información original. Las imágenes pertenecen a los medios indicados en su pie.</p>
<h2 id="correcciones">Correcciones</h2><p>Si detectas un error, escríbenos a {E(SITE.get("contacto") or "la dirección de contacto")} y lo corregiremos lo antes posible. Si una noticia contiene un error relevante, se corrige o se retira.</p>
<h2>Independencia</h2><p>No publicamos contenido patrocinado sin indicarlo. Si en algún momento publicamos una pieza patrocinada, estará marcada claramente como tal.</p></div>''' + footer(day))

    import shutil as _sh
    for f in (ROOT / "static").glob("*"):
        _sh.copy(f, OUT / f.name)

    # --- newsletter del día (la envía /api/enviar) ---
    hoy_arts = [a for a in items if (now - d_of(a)).total_seconds() < 26 * 3600][:10] or items[:8]
    def _nl_item(a):
        return (f'<tr><td style="padding:14px 0;border-bottom:1px solid #ddd"><p style="margin:0 0 4px;font:bold 11px Arial,sans-serif;letter-spacing:1px;text-transform:uppercase;color:#555">{E(kicker(a))}</p>'
                f'<a href="{URL}{E(a["u"])}" style="font:bold 20px Georgia,serif;color:#111;text-decoration:none">{E(a["t"])}</a>'
                f'<p style="margin:6px 0 0;font:16px/1.5 Georgia,serif;color:#333">{E(a["s"])}</p></td></tr>')
    nl_html = (f'<div style="background:#fff;padding:16px"><table role="presentation" width="100%" style="max-width:600px;margin:auto;border-collapse:collapse">'
               f'<tr><td style="text-align:center;border-bottom:3px double #111;padding-bottom:10px"><a href="{URL}/" style="font:bold 34px Georgia,serif;color:#111;text-decoration:none">{E(NOMBRE)}</a>'
               f'<p style="margin:4px 0 0;font:13px Arial,sans-serif;color:#555">{E(fecha_larga(day))} · Las noticias de startups del día</p></td></tr>'
               + "".join(_nl_item(a) for a in hoy_arts)
               + f'<tr><td style="padding:18px 0;font:15px Georgia,serif"><a href="{URL}/" style="color:#111">Lee todas las noticias en diariosemilla.es</a></td></tr>'
               f'<tr><td style="font:12px/1.5 Arial,sans-serif;color:#777;border-top:1px solid #ddd;padding-top:12px">Recibes este correo porque te suscribiste en {E(NOMBRE)}. '
               f'{E(SITE.get("responsable") or "")} {E(SITE.get("domicilio") or "")} <a href="{{{{BAJA}}}}" style="color:#777">Darme de baja</a></td></tr></table></div>')
    nl_txt = (f"{NOMBRE} · {fecha_larga(day)}\n\n" + "\n\n".join(f"{a['t']}\n{a['s']}\n{URL}{a['u']}" for a in hoy_arts)
              + "\n\nDarme de baja: {{BAJA}}\n")
    write("newsletter.json", json.dumps({"fecha": day.isoformat(), "asunto": f"{hoy_arts[0]['t'][:90]} y más noticias · {NOMBRE}" if hoy_arts else NOMBRE,
                                         "html": nl_html, "texto": nl_txt}, ensure_ascii=False))
    write("suscripcion/index.html", head(f"Newsletter · {NOMBRE}", f"Suscríbete a la newsletter de {NOMBRE}.", "/suscripcion/", noindex=True)
          + masthead(day) + '''<div class="w prose"><h1 id="st">La newsletter de Diario Semilla</h1><p id="sm">Recibe cada mañana las noticias de startups más importantes.</p></div>
<script>{const q=new URLSearchParams(location.search),h=document.getElementById('st'),m=document.getElementById('sm');
if(q.has('ok')){h.textContent='¡Suscripción confirmada!';m.textContent='Desde mañana recibirás la newsletter cada mañana. Gracias por leernos.'}
else if(q.has('baja')){h.textContent='Te has dado de baja';m.textContent='Hemos borrado tu correo y no recibirás más envíos.'}
else if(q.has('error')){h.textContent='Enlace no válido';m.textContent='El enlace ha caducado o ya se usó. Puedes volver a suscribirte abajo.'}}</script>'''
          + f'<div class="w">{nl_box("/suscripcion/")}</div>' + footer(day))

    write("404.html", head(f"Página no encontrada · {NOMBRE}", "Página no encontrada.", "/404.html", noindex=True)
          + masthead(day) + '<div class="w prose"><h1>Esta página no existe</h1><p><a href="/">Volver a la portada</a></p></div>' + footer(day))

    urls = [("/", "hourly", "1.0")] + [(f"/{s}/", "daily", "0.8") for s, *_ in TEMAS] + guide_urls + [("/archivo/", "daily", "0.5"), ("/quienes-somos/", "monthly", "0.3"), ("/politica-editorial/", "monthly", "0.3")] + tag_urls + [(u, "daily", "0.6") for u in all_urls] \
        + [(f"/archivo/{d}/", "never", "0.4") for d in days]
    sm = "".join(f"<url><loc>{URL}{u}</loc><lastmod>{day.isoformat()}</lastmod><changefreq>{c}</changefreq><priority>{p}</priority></url>" for u, c, p in urls)
    pubd = lambda a: a["art"].get("publicado") or a["when"]
    sm += "".join(f"<url><loc>{URL}{a['u']}</loc><lastmod>{pubd(a)[:10]}</lastmod><changefreq>monthly</changefreq><priority>0.7</priority></url>" for a in items)
    news = "".join(f"<url><loc>{URL}{a['u']}</loc><news:news><news:publication><news:name>{E(NOMBRE)}</news:name><news:language>es</news:language>"
                   f"</news:publication><news:publication_date>{pubd(a)}</news:publication_date><news:title>{E(a['t'])}</news:title></news:news></url>"
                   for a in items if (now - dt.datetime.fromisoformat(pubd(a))).total_seconds() < 48 * 3600)
    write("news-sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
          f'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">{news}</urlset>')
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>')
    if SITE.get("indexnow_key"):
        write(f"{SITE['indexnow_key']}.txt", SITE["indexnow_key"])
    write(".well-known/atproto-did", "did:plc:qe7ds4pctyooygwo72zb3nqr")  # Bluesky: @diariosemilla.es
    write("admin/index.html", (ROOT / "admin.html").read_text(encoding="utf-8"))
    ia = "".join(f"User-agent: {b}\nAllow: /\nDisallow: /admin/\nDisallow: /api/\n\n" for b in ['Googlebot', 'Bingbot', 'GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'PerplexityBot', 'Perplexity-User', 'ClaudeBot', 'Claude-SearchBot', 'Claude-User', 'Google-Extended', 'Applebot', 'Applebot-Extended', 'DuckAssistBot', 'MistralAI-User'])
    write("robots.txt", f"# Diario Semilla: buscadores y asistentes de IA son bienvenidos. Resumen para IA: {URL}/llms.txt\n\n"
          + ia + f"User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /api/\n\nSitemap: {URL}/sitemap.xml\nSitemap: {URL}/news-sitemap.xml\n")
    # llms.txt: guía en Markdown para asistentes de IA (ChatGPT, Claude, Perplexity...)
    ll = [f"# {NOMBRE}", "", f"> {SITE.get('lema', '')}. Diario digital en español sobre startups, rondas de financiación, "
          "inteligencia artificial y emprendimiento joven, con noticias nuevas cada día.", "",
          "Cada noticia indica su fecha de publicación y enlaza la fuente original en la que se basa. "
          "Las noticias empiezan con un recuadro de «Claves» y muchas terminan con preguntas y respuestas.", "",
          "## Secciones", ""] + [f"- [{t}]({URL}/{sl}/): {intro}" for sl, t, intro, _ in TEMAS] + [
          f"- [Guías para emprender]({URL}/guias/): explicaciones prácticas sobre cómo crear y financiar una startup.",
          f"- [Archivo por días]({URL}/archivo/)", f"- [Quiénes somos]({URL}/quienes-somos/)",
          f"- [Política editorial]({URL}/politica-editorial/)", "", "## Guías", ""]
    ll += [f"- [{g['titulo']}]({URL}/guias/{g['slug']}/)" for g in load_guias()]
    ll += ["", "## Últimas noticias", ""]
    for a in items[:80]:
        art = a["art"]
        res = " ".join(art.get("claves") or []) or art["entradilla"]
        ll.append(f"- [{art['titulo']}]({URL}{a['u']}) ({a['when'][:10]}): {res}")
    ll += ["", "## Más", "", f"- [Sitemap]({URL}/sitemap.xml)", f"- [RSS]({URL}/feed.xml)", f"- Contacto: {SITE.get('contacto', '')}"]
    write("llms.txt", "\n".join(ll) + "\n")
    rss = "".join(f"<item><title>{E(a['t'])}</title><link>{URL}{E(a['u'])}</link><guid>{URL}{E(a['u'])}</guid>"
                  f"<pubDate>{email.utils.format_datetime(d_of(a))}</pubDate><description>{E(a['s'])}</description></item>" for a in store[:50])
    write("feed.xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{E(NOMBRE)}</title><link>{URL}/</link>'
          f'<description>{E(SITE["lema"])}</description><language>es</language>{rss}</channel></rss>')
    write("manifest.webmanifest", json.dumps({"name": NOMBRE, "short_name": NOMBRE, "start_url": "/", "display": "standalone",
                                              "background_color": "#ffffff", "theme_color": "#111111",
                                              "icons": [{"src": "/favicon.svg", "sizes": "any", "type": "image/svg+xml"}]}, ensure_ascii=False))
    write("favicon.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#111"/>'
          '<text x="32" y="47" text-anchor="middle" font-family="Georgia,serif" font-size="44" font-weight="700" fill="#fff">S</text></svg>')
    write("_headers", "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
          "/*.html\n  Cache-Control: public, max-age=600\n")
    print(f"Edición del {day}: {len(recent)} noticias en portada, {len(days)} días en archivo")


if __name__ == "__main__":
    main()
