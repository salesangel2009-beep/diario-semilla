// Panel de administración: sesiones por enlace mágico, base de datos D1 y utilidades.
import { BASE, enviar, token } from "./newsletter.js";

export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
  });

export const admins = (env) =>
  String(env.ADMINS || "").toLowerCase().split(",").map((s) => s.trim()).filter(Boolean);

// --- base de datos (D1, binding DB). Las tablas se crean solas la primera vez. ---
let listo = false;
export async function db(env) {
  if (!env.DB) throw new Error("Falta la base de datos D1 (binding DB)");
  if (!listo) {
    await env.DB.batch([
      env.DB.prepare("CREATE TABLE IF NOT EXISTS views (day TEXT, path TEXT, n INTEGER, PRIMARY KEY (day, path))"),
      env.DB.prepare("CREATE TABLE IF NOT EXISTS refs (day TEXT, host TEXT, n INTEGER, PRIMARY KEY (day, host))"),
      env.DB.prepare("CREATE TABLE IF NOT EXISTS manual (slug TEXT PRIMARY KEY, data TEXT NOT NULL, autor TEXT, creado TEXT, borrado INTEGER DEFAULT 0)"),
    ]);
    listo = true;
  }
  return env.DB;
}

// --- sesiones ---
const COOKIE = "ds_admin";

export async function usuario(request, env) {
  const c = request.headers.get("cookie") || "";
  const m = c.match(/(?:^|;\s*)ds_admin=([0-9a-f]{36})/);
  if (!m || !env.NEWSLETTER) return null;
  const email = await env.NEWSLETTER.get("ses:" + m[1]);
  return email && admins(env).includes(email) ? email : null;
}

// Para peticiones que cambian datos: sesión válida y que vengan de nuestra propia web.
export async function exigir(request, env) {
  const email = await usuario(request, env);
  if (!email) return { error: json({ ok: false, error: "No has iniciado sesión." }, 401) };
  if (request.method !== "GET") {
    const origin = request.headers.get("origin");
    if (origin && origin !== BASE && !origin.endsWith(".diario-semilla.pages.dev")) {
      return { error: json({ ok: false, error: "Origen no permitido." }, 403) };
    }
  }
  return { email };
}

export async function pedirEnlace(env, email) {
  const t = token();
  await env.NEWSLETTER.put("login:" + t, email, { expirationTtl: 900 });
  const url = `${BASE}/api/admin/entrar?t=${t}`;
  return enviar(env, [{
    from: env.ADMIN_FROM || "Diario Semilla <acceso@diariosemilla.es>",
    to: [email],
    subject: "Tu enlace para entrar al panel de Diario Semilla",
    html: `<div style="font-family:Georgia,serif;max-width:520px;margin:auto;color:#111"><h1 style="font-size:24px;border-bottom:3px double #111;padding-bottom:8px">Diario Semilla · Panel</h1>
<p>Pulsa el botón para entrar. El enlace caduca en 15 minutos y solo sirve una vez.</p>
<p><a href="${url}" style="display:inline-block;background:#111;color:#fff;padding:12px 20px;text-decoration:none;font-family:Arial,sans-serif;font-weight:bold">Entrar al panel</a></p>
<p style="font-size:13px;color:#666">Si no lo has pedido tú, ignora este correo.</p></div>`,
    text: `Entra al panel de Diario Semilla (caduca en 15 minutos): ${url}`,
  }]);
}

export async function abrirSesion(env, t) {
  if (!/^[0-9a-f]{36}$/.test(t)) return null;
  const email = await env.NEWSLETTER.get("login:" + t);
  if (!email) return null;
  await env.NEWSLETTER.delete("login:" + t);
  return crearSesion(env, email);
}

export async function crearSesion(env, email) {
  if (!admins(env).includes(email)) return null;
  const id = token();
  await env.NEWSLETTER.put("ses:" + id, email, { expirationTtl: 60 * 60 * 24 * 30 });
  return `${COOKIE}=${id}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${60 * 60 * 24 * 30}`;
}

export async function cerrarSesion(request, env) {
  const m = (request.headers.get("cookie") || "").match(/(?:^|;\s*)ds_admin=([0-9a-f]{36})/);
  if (m) await env.NEWSLETTER.delete("ses:" + m[1]);
  return `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;
}

// --- contraseñas: PBKDF2-SHA256, guardadas en KV como pw:<email> = iter$sal$hash ---
const hex = (b) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
const unhex = (h) => new Uint8Array(h.match(/../g).map((x) => parseInt(x, 16)));
async function derivar(clave, sal, iter) {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(clave), "PBKDF2", false, ["deriveBits"]);
  return crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: sal, iterations: iter }, k, 256);
}
export async function guardarClave(env, email, clave) {
  const sal = crypto.getRandomValues(new Uint8Array(16)), iter = 100000;
  await env.NEWSLETTER.put("pw:" + email, `${iter}$${hex(sal)}$${hex(await derivar(clave, sal, iter))}`);
}
export const tieneClave = async (env, email) => !!(await env.NEWSLETTER.get("pw:" + email));
export async function comprobarClave(env, email, clave) {
  const v = await env.NEWSLETTER.get("pw:" + email);
  if (!v) return false;
  const [iter, sal, h] = v.split("$");
  const a = unhex(hex(await derivar(clave, unhex(sal), +iter))), b = unhex(h);
  let d = a.length ^ b.length;
  for (let i = 0; i < Math.min(a.length, b.length); i++) d |= a[i] ^ b[i];
  return d === 0;
}
// máximo 8 intentos fallidos cada 15 minutos por correo
export async function intentos(env, email, fallo) {
  const k = "intentos:" + email, n = parseInt((await env.NEWSLETTER.get(k)) || "0", 10);
  if (fallo) await env.NEWSLETTER.put(k, String(n + 1), { expirationTtl: 900 });
  return n;
}

export function slugify(s) {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80).replace(/-+$/, "");
}

export const hoy = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Madrid" }).format(new Date());
