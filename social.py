"""Publica las noticias nuevas de Diario Semilla en redes sociales.

Lee https://diariosemilla.es/social.json (lo genera generate.py) y publica en cada red que tenga
sus claves configuradas (secretos de GitHub). Lo que ya se publicó se apunta en data/social.json.

Redes y secretos:
  Telegram   TELEGRAM_BOT_TOKEN, TELEGRAM_CANAL (p. ej. @diariosemilla)
  Bluesky    BSKY_HANDLE (p. ej. diariosemilla.es), BSKY_APP_PASSWORD (contraseña de aplicación)
  Facebook   FB_PAGE_ID, FB_PAGE_TOKEN (token de página, de larga duración)
  Instagram  IG_USER_ID (cuenta profesional vinculada a la página) + FB_PAGE_TOKEN
Opcional: SOCIAL_MAX (noticias por red y pasada, 3), SOCIAL_HORAS (antigüedad máxima, 48).
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ESTADO = ROOT / "data" / "social.json"
BASE = "https://diariosemilla.es"
GRAPH = os.environ.get("GRAPH_URL", "https://graph.facebook.com/v23.0")
MAX = int(os.environ.get("SOCIAL_MAX", "3"))
HORAS = int(os.environ.get("SOCIAL_HORAS", "48"))
E = os.environ.get


def http(url, data=None, headers=None, method=None, raw=False):
    h = {"User-Agent": "DiarioSemillaBot/1.0 (+https://diariosemilla.es)"}
    h.update(headers or {})
    if isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read()
            return b if raw else json.loads(b or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read()[:400].decode('utf-8', 'replace')}") from None


def hashtags(etiquetas, n=4):
    out = []
    for t in etiquetas:
        t = unicodedata.normalize("NFD", t)
        t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        t = "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", t) if w)
        if t and not t.isdigit() and t not in out:
            out.append("#" + t)
    return " ".join(out[:n])


# ---------------- redes ----------------

def telegram(n):
    txt = (f"<b>{esc(n['titulo'])}</b>\n\n{esc(n['entradilla'])}\n\n"
           f"<a href=\"{n['url']}\">Leer la noticia completa</a>")
    datos = {"chat_id": E("TELEGRAM_CANAL"), "parse_mode": "HTML"}
    if n.get("tarjeta"):
        return http(f"https://api.telegram.org/bot{E('TELEGRAM_BOT_TOKEN')}/sendPhoto",
                    {**datos, "photo": n["tarjeta"], "caption": txt[:1024]})
    return http(f"https://api.telegram.org/bot{E('TELEGRAM_BOT_TOKEN')}/sendMessage", {**datos, "text": txt})


_bsky = {}


def bluesky(n):
    if not _bsky:
        s = http("https://bsky.social/xrpc/com.atproto.server.createSession",
                 json.dumps({"identifier": E("BSKY_HANDLE"), "password": E("BSKY_APP_PASSWORD")}).encode(),
                 {"Content-Type": "application/json"})
        _bsky.update(jwt=s["accessJwt"], did=s["did"])
    auth = {"Authorization": "Bearer " + _bsky["jwt"]}
    embed = {"$type": "app.bsky.embed.external",
             "external": {"uri": n["url"], "title": n["titulo"][:300], "description": n["entradilla"][:1000]}}
    if n.get("tarjeta_h") or n.get("tarjeta"):
        img = http(n.get("tarjeta_h") or n["tarjeta"], raw=True)
        blob = http("https://bsky.social/xrpc/com.atproto.repo.uploadBlob", img, {**auth, "Content-Type": "image/jpeg"})
        embed["external"]["thumb"] = blob["blob"]
    texto = n["titulo"]
    if len(texto) > 290:
        texto = texto[:287] + "…"
    rec = {"$type": "app.bsky.feed.post", "text": texto, "langs": ["es"], "embed": embed,
           "createdAt": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")}
    return http("https://bsky.social/xrpc/com.atproto.repo.createRecord",
                json.dumps({"repo": _bsky["did"], "collection": "app.bsky.feed.post", "record": rec}).encode(),
                {**auth, "Content-Type": "application/json"})


def facebook(n):
    msg = f"{n['titulo']}\n\n{n['entradilla']}\n\n{hashtags(n['etiquetas'], 3)}".strip()
    return http(f"{GRAPH}/{E('FB_PAGE_ID')}/feed", {"message": msg, "link": n["url"], "access_token": E("FB_PAGE_TOKEN")})


def instagram(n):
    if not n.get("tarjeta"):
        raise RuntimeError("sin tarjeta")
    cap = (f"{n['titulo']}\n\n{n['entradilla']}\n\n"
           f"📰 Noticia completa en diariosemilla.es (enlace en la bio)\n\n"
           f"{hashtags(n['etiquetas'], 5)} #startups #emprendimiento #DiarioSemilla")
    tok = E("FB_PAGE_TOKEN")
    c = http(f"{GRAPH}/{E('IG_USER_ID')}/media", {"image_url": n["tarjeta"], "caption": cap[:2200], "access_token": tok})
    for _ in range(10):  # espera a que Instagram procese la imagen
        st = http(f"{GRAPH}/{c['id']}?fields=status_code&access_token={urllib.parse.quote(tok)}")
        if st.get("status_code") in ("FINISHED", None):
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError("Instagram no pudo procesar la imagen")
        time.sleep(3)
    return http(f"{GRAPH}/{E('IG_USER_ID')}/media_publish", {"creation_id": c["id"], "access_token": tok})


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


REDES = {
    "telegram": (telegram, ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CANAL"]),
    "bluesky": (bluesky, ["BSKY_HANDLE", "BSKY_APP_PASSWORD"]),
    "facebook": (facebook, ["FB_PAGE_ID", "FB_PAGE_TOKEN"]),
    "instagram": (instagram, ["IG_USER_ID", "FB_PAGE_TOKEN"]),
}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    activas = {k: f for k, (f, req) in REDES.items() if all(E(x) for x in req)}
    if not activas:
        print("Ninguna red configurada todavía.")
        return
    noticias = http(f"{BASE}/social.json?t={int(time.time())}")
    estado = json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {}
    ahora = dt.datetime.now(dt.timezone.utc)

    def reciente(n):
        try:
            return (ahora - dt.datetime.fromisoformat(n["publicado"])).total_seconds() < HORAS * 3600
        except Exception:
            return False

    for red, f in activas.items():
        hechas = estado.setdefault(red, {})
        fallos = estado.setdefault("_fallos", {}).setdefault(red, {})
        pend = [n for n in noticias if n["slug"] not in hechas and reciente(n) and fallos.get(n["slug"], 0) < 3]
        pend.sort(key=lambda n: n["publicado"])  # primero las más antiguas
        print(f"{red}: {len(pend)} pendientes, publico {min(MAX, len(pend))}")
        for n in pend[:MAX]:
            try:
                f(n)
                hechas[n["slug"]] = ahora.isoformat(timespec="seconds")
                print(f"  ✓ {n['titulo'][:70]}")
            except Exception as e:
                fallos[n["slug"]] = fallos.get(n["slug"], 0) + 1
                print(f"  ✗ {n['titulo'][:50]}: {e}")
            time.sleep(5)
        # no guardar historial infinito
        corte = (ahora - dt.timedelta(days=30)).isoformat()
        estado[red] = {k: v for k, v in hechas.items() if v >= corte}
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
