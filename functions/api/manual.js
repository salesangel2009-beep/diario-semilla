// GET /api/manual -> noticias escritas a mano en el panel (públicas: son las que se publican).
// Las lee generate.py para construir la web.
import { db } from "../../lib/admin.js";

export async function onRequestGet({ env }) {
  const D = await db(env);
  const r = await D.prepare("SELECT data FROM manual WHERE borrado = 0 ORDER BY creado").all();
  return new Response(JSON.stringify(r.results.map((x) => JSON.parse(x.data))), {
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}
