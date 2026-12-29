// Baja de la newsletter. GET desde el enlace del correo y POST "un clic" (List-Unsubscribe-Post).
// Borra el correo por completo.
import { BASE } from "../../lib/newsletter.js";

async function baja(request, env) {
  const t = new URL(request.url).searchParams.get("t") || "";
  if (!/^[0-9a-f]{36}$/.test(t) || !env.NEWSLETTER) return false;
  const email = await env.NEWSLETTER.get("tok:" + t);
  if (!email) return true; // ya estaba dado de baja
  await env.NEWSLETTER.delete("sub:" + email);
  await env.NEWSLETTER.delete("tok:" + t);
  return true;
}

export async function onRequestGet({ request, env }) {
  const ok = await baja(request, env);
  return Response.redirect(`${BASE}/suscripcion/?${ok ? "baja=1" : "error=1"}`, 302);
}

export async function onRequestPost({ request, env }) {
  await baja(request, env);
  return new Response("ok");
}
