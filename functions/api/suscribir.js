// Alta en la newsletter con doble confirmación.
// POST /api/suscribir  {email, consentimiento, origen, web (trampa anti-bots)}
// Guarda sub:<email> (estado "pendiente") y tok:<token> -> email, y manda el correo de confirmación.
import { json, token, enviar, correoConfirmacion } from "../../lib/newsletter.js";

export async function onRequestPost({ request, env }) {
  if (!env.NEWSLETTER) return json({ ok: false, error: "Suscripciones no disponibles ahora mismo." }, 503);
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: "Petición no válida." }, 400);
  }
  if (body.web) return json({ ok: true, pendiente: true }); // campo trampa relleno: bot
  const email = String(body.email || "").trim().toLowerCase();
  if (!/^[^\s@]{1,64}@[^\s@]{1,190}\.[a-z]{2,24}$/.test(email)) {
    return json({ ok: false, error: "Revisa el correo electrónico." }, 400);
  }
  if (body.consentimiento !== true) {
    return json({ ok: false, error: "Tienes que aceptar la política de privacidad." }, 400);
  }
  const key = "sub:" + email;
  const prev = await env.NEWSLETTER.getWithMetadata(key);
  if (prev.metadata?.estado === "activo") return json({ ok: true, ya: true });

  const t = prev.metadata?.token || token();
  const enviado = await enviar(env, [correoConfirmacion(env, email, t)]);
  const dato = {
    email,
    alta: new Date().toISOString(),
    origen: String(body.origen || "").slice(0, 200),
    consentimiento: "politica-privacidad-v1",
  };
  await env.NEWSLETTER.put(key, JSON.stringify(dato), { metadata: { estado: "pendiente", token: t, aviso: enviado } });
  await env.NEWSLETTER.put("tok:" + t, email);
  return json({ ok: true, pendiente: true });
}

export const onRequest = () => json({ ok: false, error: "Método no permitido." }, 405);
