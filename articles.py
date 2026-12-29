"""Redacción de Diario Semilla: convierte noticias de referencia en artículos propios.

Para cada noticia nueva lee el texto del artículo original y pide a Claude que
escriba una pieza nueva con sus palabras, citando siempre la fuente.
Sin ANTHROPIC_API_KEY no escribe nada nuevo (la web se genera con lo ya escrito).
"""
import datetime as dt
import html
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ART = ROOT / "data" / "articles.json"
MAX_PER_RUN = int(os.environ.get("MAX_ARTICULOS", "20"))
MODEL = os.environ.get("MODELO", "claude-opus-5-5")
UA = "Mozilla/5.0 (compatible; DiarioSemilla/1.0)"

SYSTEM = """Eres periodista de Diario Semilla, un diario digital en español sobre startups y emprendimiento.
Recibes una noticia publicada por otro medio y escribes una pieza NUEVA para Diario Semilla.

Reglas:
- Usa solo los hechos que aparecen en el texto de referencia. No inventes datos, cifras, fechas, nombres ni declaraciones.
- Escribe con tus propias palabras y tu propia estructura. No copies frases del original. Si mencionas lo que dijo alguien, parafrasea y atribúyelo ("según explicó a <medio>").
- Tono informativo y neutral, sin adjetivos promocionales ni opiniones. Nada de "increíble", "revolucionario", etc.
- Español de España, claro y directo. Párrafos cortos (2-4 frases).
- Titular propio, distinto al original, de 60-95 caracteres, con las palabras clave que buscaría un lector (nombres propios, ciudad, empresa, cifra).
- Entradilla de 1-2 frases que responda qué, quién y dónde.
- Cuerpo de 4 a 7 párrafos (unas 300-450 palabras), con contexto útil que esté en la fuente.
- meta_descripcion de 140-158 caracteres para Google.
- slug: 4-9 palabras en minúsculas sin tildes separadas por guiones.
- claves: 3 o 4 frases cortas (máximo 22 palabras cada una) con los datos esenciales: quién, qué, cuánto, dónde y cuándo. Cada clave debe entenderse sola, con nombres propios y cifras concretas, sin pronombres que remitan a otra frase.
- preguntas: 2 o 3 preguntas que se haría un lector sobre la noticia, cada una con una respuesta de 1-2 frases basada solo en la fuente. Formato: [{"p": "¿...?", "r": "..."}].
- relevante = false si la noticia no trata de startups, emprendimiento, inversión en empresas emergentes, innovación empresarial o jóvenes emprendedores; en ese caso rellena el resto con texto vacío."""

SCHEMA = {
    "type": "object",
    "properties": {
        "relevante": {"type": "boolean"},
        "titulo": {"type": "string"},
        "entradilla": {"type": "string"},
        "cuerpo": {"type": "array", "items": {"type": "string"}},
        "meta_descripcion": {"type": "string"},
        "slug": {"type": "string"},
        "etiquetas": {"type": "array", "items": {"type": "string"}},
        "claves": {"type": "array", "items": {"type": "string"}},
        "preguntas": {"type": "array", "items": {"type": "object", "properties": {"p": {"type": "string"}, "r": {"type": "string"}},
                                                 "required": ["p", "r"], "additionalProperties": False}},
    },
    "required": ["relevante", "titulo", "entradilla", "cuerpo", "meta_descripcion", "slug", "etiquetas", "claves", "preguntas"],
    "additionalProperties": False,
}


def load():
    return json.loads(ART.read_text(encoding="utf-8")) if ART.exists() else []


def save(arts):
    ART.parent.mkdir(exist_ok=True)
    ART.write_text(json.dumps(arts, ensure_ascii=False, indent=0), encoding="utf-8")


def slugify(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:80] or "noticia"


def source_text(url):
    """Texto principal del artículo original (párrafos <p> largos)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "es-ES,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=15) as r:
        page = r.read()[:1_500_000].decode("utf-8", "ignore")
    page = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", page)
    m = re.search(r"(?is)<article[^>]*>(.*?)</article>", page)
    zone = m.group(1) if m and len(m.group(1)) > 2000 else page
    paras = []
    for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", zone):
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
        if len(t) > 70 and not re.search(r"cookies|suscr[ií]b|newsletter|todos los derechos|política de privacidad", t, re.I):
            paras.append(t)
    return "\n\n".join(paras)[:14000]


DS_FORMAT = """

Responde SOLO con un objeto JSON con estas claves:
{"relevante": true, "titulo": "...", "entradilla": "...", "cuerpo": ["párrafo 1", "párrafo 2", "..."],
 "meta_descripcion": "...", "slug": "palabras-separadas-por-guiones", "etiquetas": ["...", "..."],
 "claves": ["...", "...", "..."], "preguntas": [{"p": "¿...?", "r": "..."}, {"p": "¿...?", "r": "..."}]}"""


def write_one_deepseek(item, text):
    prompt = (f"Medio de referencia: {item['m']}\nTitular original: {item['t']}\n"
              f"Fecha: {item['when'][:10]}\n\nTexto de referencia:\n{text}")
    body = json.dumps({
        "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        "messages": [{"role": "system", "content": SYSTEM + DS_FORMAT}, {"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
        "max_tokens": 4000,
        "temperature": 0.7,
    }).encode()
    req = urllib.request.Request("https://api.deepseek.com/chat/completions", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read())
    choice = data["choices"][0]
    if choice.get("finish_reason") != "stop":
        print(f"    ! parada: {choice.get('finish_reason')}")
        return None
    out = json.loads(choice["message"]["content"])
    for k, v in (("relevante", False), ("titulo", ""), ("entradilla", ""), ("cuerpo", []),
                 ("meta_descripcion", ""), ("slug", ""), ("etiquetas", []), ("claves", []), ("preguntas", [])):
        out.setdefault(k, v)
    return out


def write_one(client, item, text):
    prompt = (f"Medio de referencia: {item['m']}\nTitular original: {item['t']}\n"
              f"Fecha: {item['when'][:10]}\n\nTexto de referencia:\n{text}")
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=8000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason != "end_turn":
        print(f"    ! parada: {resp.stop_reason}")
        return None
    txt = next((b.text for b in resp.content if b.type == "text"), "")
    return json.loads(txt)


STOP = set("de la el los las un una y o en a por para con del al que se su sus es lo como mas más ya sobre tras ante".split())


def words(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]{3,}", t) if w not in STOP}


def similar(a, b):
    wa, wb = words(a), words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.5


def priority(a):
    score = 0
    if "emprendimiento-joven" in a.get("temas", []):
        score += 2
    if "rondas" in a.get("temas", []):
        score += 1
    return (-score, a["when"])


def run(store):
    """Escribe artículos para las noticias de referencia que aún no tienen uno."""
    arts = load()
    done = {a["fuente_url"] for a in arts} | {a["u"] for a in store if a.get("skip")}
    pending = [a for a in store if a["u"] not in done and "news.google.com" not in a["u"]]
    pending.sort(key=priority)
    use_ds = bool(os.environ.get("DEEPSEEK_API_KEY"))
    if not use_ds and not os.environ.get("ANTHROPIC_API_KEY"):
        print(f"  Redacción: sin DEEPSEEK_API_KEY ni ANTHROPIC_API_KEY, {len(pending)} noticias pendientes")
        return arts
    if use_ds:
        client = None
        print("  Redacción con DeepSeek")
    else:
        import anthropic
        client = anthropic.Anthropic()
        print("  Redacción con Claude")
    slugs = {a["slug"] for a in arts}
    written = 0
    for item in pending:
        if written >= MAX_PER_RUN:
            break
        if any(similar(item["t"], x.get("fuente_titulo") or "") or similar(item["t"], x["titulo"]) for x in arts):
            item["skip"] = True  # la misma historia ya está publicada
            continue
        try:
            text = source_text(item["u"])
        except Exception as e:
            print(f"    ! no se pudo leer {item['u'][:60]}: {e}")
            item["skip"] = True
            continue
        site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
        if any(t.lower() in (item["t"] + " " + text).lower() for t in site.get("excluir", [])):
            continue  # tema aplazado: se queda pendiente para más adelante
        if len(text) < 600:
            item["skip"] = True
            continue
        try:
            out = write_one_deepseek(item, text) if use_ds else write_one(client, item, text)
        except json.JSONDecodeError:
            continue
        except urllib.error.HTTPError as e:
            print(f"    ! DeepSeek HTTP {e.code}: {e.read()[:200]!r}")
            break
        except Exception as e:  # errores de red o de la API: paramos y lo dejamos para mañana
            print(f"    ! error de la API: {type(e).__name__}: {e}")
            break
        item["skip"] = True
        if not out or not out["relevante"] or len(out["cuerpo"]) < 3:
            continue
        if any(similar(out["titulo"], x["titulo"]) for x in arts):
            continue  # misma historia que una ya publicada
        slug = slugify(out["slug"] or out["titulo"])
        base, n = slug, 2
        while slug in slugs:
            slug, n = f"{base}-{n}", n + 1
        slugs.add(slug)
        arts.append({
            "slug": slug, "titulo": out["titulo"].strip(), "entradilla": out["entradilla"].strip(),
            "cuerpo": [p.strip() for p in out["cuerpo"] if p.strip()], "meta": out["meta_descripcion"].strip(),
            "etiquetas": out["etiquetas"][:6], "img": item.get("img"), "fuente": item["m"], "fuente_url": item["u"],
            "fuente_titulo": item["t"], "when": item["when"],
            "claves": limpia_claves(out.get("claves")), "preguntas": limpia_preguntas(out.get("preguntas")),
            "publicado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        })
        written += 1
        print(f"    + {out['titulo'][:80]}")
    if use_ds:
        completar(arts)
    save(arts)
    print(f"  Redacción: {written} artículos nuevos, {len(arts)} en total")
    return arts


def limpia_claves(v):
    return [str(x).strip() for x in (v or []) if str(x).strip()][:4]


def limpia_preguntas(v):
    out = []
    for q in v or []:
        if isinstance(q, dict) and str(q.get("p", "")).strip() and str(q.get("r", "")).strip():
            out.append({"p": str(q["p"]).strip(), "r": str(q["r"]).strip()})
    return out[:3]


COMPLETAR = """Eres editor de Diario Semilla. Recibes una noticia ya publicada por el diario.
Devuelve SOLO un objeto JSON {"claves": [...], "preguntas": [{"p": "¿...?", "r": "..."}]} con:
- claves: 3 o 4 frases cortas (máximo 22 palabras) con los datos esenciales (quién, qué, cuánto, dónde, cuándo). Cada una se entiende sola, con nombres propios y cifras.
- preguntas: 2 o 3 preguntas de un lector con respuesta de 1-2 frases.
Usa solo información que esté en la noticia. No inventes nada."""


def completar(arts, maximo=25):
    """Añade claves y preguntas a las noticias antiguas que no las tienen (DeepSeek, muy barato)."""
    hechas = 0
    for a in arts:
        if hechas >= maximo:
            break
        if a.get("claves") or a.get("manual"):
            continue
        texto = f"Titular: {a['titulo']}\nEntradilla: {a['entradilla']}\n\n" + "\n\n".join(a["cuerpo"])
        body = json.dumps({
            "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            "messages": [{"role": "system", "content": COMPLETAR}, {"role": "user", "content": texto}],
            "response_format": {"type": "json_object"}, "max_tokens": 1200, "temperature": 0.3,
        }).encode()
        req = urllib.request.Request("https://api.deepseek.com/chat/completions", data=body, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"]})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(json.loads(r.read())["choices"][0]["message"]["content"])
        except Exception as e:
            print(f"    ! claves {a['slug'][:40]}: {type(e).__name__}")
            break
        a["claves"], a["preguntas"] = limpia_claves(out.get("claves")), limpia_preguntas(out.get("preguntas"))
        hechas += 1
    if hechas:
        print(f"  Claves añadidas a {hechas} noticias antiguas")
