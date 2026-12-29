// Utilidades compartidas de la newsletter (los archivos con _ no son rutas).
export const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8" } });

export const BASE = "https://diariosemilla.es";

export const from = (env) => env.NL_FROM || "Diario Semilla <boletin@diariosemilla.es>";

export const hoyMadrid = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Madrid" }).format(new Date());

export function token() {
  const b = new Uint8Array(18);
  crypto.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

// Envía uno o varios correos con Resend. Devuelve true si Resend los acepta.
export async function enviar(env, correos) {
  if (!env.RESEND_API_KEY || !correos.length) return false;
  const lote = correos.length > 1;
  const r = await fetch(`https://api.resend.com/emails${lote ? "/batch" : ""}`, {
    method: "POST",
    headers: { authorization: `Bearer ${env.RESEND_API_KEY}`, "content-type": "application/json" },
    body: JSON.stringify(lote ? correos : correos[0]),
  });
  if (!r.ok) console.log("Resend", r.status, await r.text());
  return r.ok;
}

export function correoConfirmacion(env, email, t) {
  const url = `${BASE}/api/confirmar?t=${t}`;
  return {
    from: from(env),
    to: [email],
    subject: "Confirma tu suscripción a Diario Semilla",
    html: `<div style="font-family:Georgia,serif;max-width:560px;margin:auto;color:#111">
<h1 style="font-size:26px;border-bottom:3px double #111;padding-bottom:8px">Diario Semilla</h1>
<p style="font-size:17px">Gracias por apuntarte a la newsletter. Para empezar a recibirla, confirma que este es tu correo:</p>
<p><a href="${url}" style="display:inline-block;background:#111;color:#fff;padding:12px 20px;text-decoration:none;font-family:Arial,sans-serif;font-weight:bold">Confirmar suscripción</a></p>
<p style="font-size:14px;color:#555">Si no te has apuntado tú, ignora este mensaje y no recibirás nada más.</p></div>`,
    text: `Confirma tu suscripción a la newsletter de Diario Semilla: ${url}\n\nSi no te has apuntado tú, ignora este mensaje.`,
  };
}
