// POST /api/enviar  -> manda la newsletter del día a los suscriptores confirmados.
// Lo llama el workflow de GitHub tras publicar la edición de la mañana.
// No necesita clave: solo envía la edición de HOY (fecha de Madrid) y una sola vez al día,
// así que llamarlo de más no tiene efecto. De paso reenvía la confirmación a quien no la recibió.
import { json, from, hoyMadrid, enviar, correoConfirmacion, BASE } from "../../lib/newsletter.js";

export async function onRequestPost({ request, env }) {
  if (!env.NEWSLETTER) return json({ ok: false, error: "sin KV" }, 503);
  if (!env.RESEND_API_KEY) return json({ ok: false, error: "falta RESEND_API_KEY" }, 503);

  // suscriptores
  const activos = [], sinAviso = [];
  let cursor;
  do {
    const l = await env.NEWSLETTER.list({ prefix: "sub:", cursor });
    for (const k of l.keys) {
      const m = k.metadata || {};
      const email = k.name.slice(4);
      if (m.estado === "activo") activos.push({ email, t: m.token });
      else if (m.token && !m.aviso) sinAviso.push({ email, t: m.token });
    }
    cursor = l.list_complete ? null : l.cursor;
  } while (cursor);

  // confirmaciones pendientes (p. ej. altas hechas antes de configurar el envío)
  let avisos = 0;
  for (const s of sinAviso.slice(0, 40)) {
    if (await enviar(env, [correoConfirmacion(env, s.email, s.t)])) {
      const cur = await env.NEWSLETTER.get("sub:" + s.email);
      await env.NEWSLETTER.put("sub:" + s.email, cur, { metadata: { estado: "pendiente", token: s.t, aviso: true } });
      avisos++;
    }
  }

  const hoy = hoyMadrid();
  const r = await env.ASSETS.fetch(new Request(new URL("/newsletter.json", request.url)));
  if (!r.ok) return json({ ok: false, error: "no hay newsletter.json", avisos });
  const nl = await r.json();
  if (nl.fecha !== hoy) return json({ ok: false, error: `la edición es del ${nl.fecha}`, avisos });
  if (await env.NEWSLETTER.get("envio:" + hoy)) return json({ ok: true, ya: true, avisos });
  await env.NEWSLETTER.put("envio:" + hoy, String(activos.length), { expirationTtl: 60 * 60 * 24 * 40 });

  let enviados = 0;
  for (let i = 0; i < activos.length; i += 100) {
    const lote = activos.slice(i, i + 100).map((s) => {
      const baja = `${BASE}/api/baja?t=${s.t}`;
      return {
        from: from(env),
        to: [s.email],
        subject: nl.asunto,
        html: nl.html.replaceAll("{{BAJA}}", baja),
        text: nl.texto.replaceAll("{{BAJA}}", baja),
        headers: { "List-Unsubscribe": `<${baja}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
      };
    });
    if (await enviar(env, lote)) enviados += lote.length;
  }
  return json({ ok: true, enviados, suscriptores: activos.length, avisos });
}

export const onRequest = () => json({ ok: false, error: "Método no permitido." }, 405);
