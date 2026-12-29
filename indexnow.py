"""Avisa a los buscadores (IndexNow: Bing, Yandex, Seznam, Naver...) de las URLs nuevas o cambiadas."""
import json, re, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent
site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
key, url = site.get("indexnow_key"), site["url"].rstrip("/")
sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
urls = re.findall(r"<loc>([^<]+)</loc>", sm)[:10000]
body = json.dumps({"host": url.split("//")[1], "key": key, "keyLocation": f"{url}/{key}.txt", "urlList": urls}).encode()
# api.indexnow.org reparte a todos; Yandex y Bing directamente por si el reparto falla
for ep in ("https://api.indexnow.org/indexnow", "https://www.bing.com/indexnow", "https://yandex.com/indexnow"):
    req = urllib.request.Request(ep, data=body, headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("IndexNow", ep, r.status, len(urls), "URLs")
    except Exception as e:
        print("IndexNow", ep, "error:", e)
