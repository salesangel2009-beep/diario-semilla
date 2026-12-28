# Diario Semilla

Periódico diario de noticias de startups (agregador: cada titular enlaza a su medio original).

- `generate.py`: recoge noticias RSS, las guarda en `data/items.json` y genera la web en `docs/`.
- `site.json`: nombre, lema, URL del sitio y datos del aviso legal (obligatorio por la LSSI).
- `.github/workflows/daily.yml`: genera la edición cada día a las 07:00 (hora de España) y hace commit.
- Cloudflare Pages: conectar este repositorio, sin comando de build, carpeta de salida `docs`.

Al comprar el dominio: cambia `url` en `site.json` y añade el dominio en Cloudflare Pages → Custom domains.
