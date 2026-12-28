"""Avisa a los buscadores (IndexNow: Bing, Yandex, Seznam, Naver...) de las URLs nuevas o cambiadas."""
import json, re, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent
site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
key, url = site.get("indexnow_key"), site["url"].rstrip("/")
sm = (ROOT / "docs" / "sitemap.xml").read_text(encoding="utf-8")
urls = re.findall(r"<loc>([^<]+)</loc>", sm)[:10000]
body = json.dumps({"host": url.split("//")[1], "key": key, "keyLocation": f"{url}/{key}.txt", "urlList": urls}).encode()
req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, headers={"Content-Type": "application/json; charset=utf-8"})
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        print("IndexNow:", r.status, len(urls), "URLs")
except Exception as e:
    print("IndexNow error:", e)
