// Alta en la newsletter de Diario Semilla. Guarda el correo en el KV "NEWSLETTER".
// POST /api/suscribir  {email, consentimiento, origen, web (trampa anti-bots)}
const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8" } });

export async function onRequestPost({ request, env }) {
  if (!env.NEWSLETTER) return json({ ok: false, error: "Suscripciones no disponibles ahora mismo." }, 503);
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: "Petición no válida." }, 400);
  }
  if (body.web) return json({ ok: true }); // campo trampa relleno: bot
  const email = String(body.email || "").trim().toLowerCase();
  if (!/^[^\s@]{1,64}@[^\s@]{1,190}\.[a-z]{2,24}$/.test(email)) {
    return json({ ok: false, error: "Revisa el correo electrónico." }, 400);
  }
  if (body.consentimiento !== true) {
    return json({ ok: false, error: "Tienes que aceptar la política de privacidad." }, 400);
  }
  const key = "sub:" + email;
  if (await env.NEWSLETTER.get(key)) return json({ ok: true, ya: true });
  await env.NEWSLETTER.put(key, JSON.stringify({
    email,
    alta: new Date().toISOString(),
    origen: String(body.origen || "").slice(0, 200),
    consentimiento: "politica-privacidad-v1",
  }));
  return json({ ok: true });
}

export const onRequest = () => json({ ok: false, error: "Método no permitido." }, 405);
