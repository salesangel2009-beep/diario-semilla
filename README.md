# Diario Semilla

Periódico diario de noticias de startups, editado por el equipo de Weblym (nombre configurable en NOMBRE, generate.py).

- `generate.py` recoge titulares reales (El Referente, Xataka, EU-Startups, Google News) y genera `docs/`.
- `weblym.json` contiene la columna patrocinada de Weblym (rota cada día). Edítala para añadir textos propios.
- `.github/workflows/daily.yml` lo ejecuta cada día a las 07:00 (hora de España) y publica en GitHub Pages.

## Puesta en marcha (una vez)
1. Crea un repositorio público en GitHub (p. ej. `diario-semilla`) y sube esta carpeta.
2. Settings → Pages → Source: "Deploy from a branch", rama `main`, carpeta `/docs`.
3. Settings → Actions → General → Workflow permissions: "Read and write".
4. Actions → "Edición diaria" → Run workflow (para la primera edición).

La web quedará en `https://TU_USUARIO.github.io/diario-semilla/`.
