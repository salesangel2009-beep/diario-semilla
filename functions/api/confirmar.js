// GET /api/confirmar?t=<token>  -> activa la suscripción y lleva a la página de gracias.
import { BASE } from "../../lib/newsletter.js";

export async function onRequestGet({ request, env }) {
  const t = new URL(request.url).searchParams.get("t") || "";
  const email = /^[0-9a-f]{36}$/.test(t) && env.NEWSLETTER ? await env.NEWSLETTER.get("tok:" + t) : null;
  if (!email) return Response.redirect(`${BASE}/suscripcion/?error=1`, 302);
  const key = "sub:" + email;
  const cur = await env.NEWSLETTER.getWithMetadata(key);
  const dato = JSON.parse(cur.value || "{}");
  dato.confirmado = dato.confirmado || new Date().toISOString();
  await env.NEWSLETTER.put(key, JSON.stringify(dato), { metadata: { estado: "activo", token: t } });
  return Response.redirect(`${BASE}/suscripcion/?ok=1`, 302);
}
