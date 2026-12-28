# Weblym Daily

Periódico diario de noticias de startups, publicado por Weblym.

- `generate.py` recoge titulares reales (El Referente, Xataka, EU-Startups, Google News) y genera `docs/`.
- `weblym.json` contiene la columna «Desde Weblym» (rota cada día). Edítala para añadir textos propios.
- `.github/workflows/daily.yml` lo ejecuta cada día a las 07:00 (hora de España) y publica en GitHub Pages.

## Puesta en marcha (una vez)
1. Crea un repositorio público en GitHub (p. ej. `weblym-daily`) y sube esta carpeta.
2. Settings → Pages → Source: "Deploy from a branch", rama `main`, carpeta `/docs`.
3. Settings → Actions → General → Workflow permissions: "Read and write".
4. Actions → "Edición diaria" → Run workflow (para la primera edición).

La web quedará en `https://TU_USUARIO.github.io/weblym-daily/`.
