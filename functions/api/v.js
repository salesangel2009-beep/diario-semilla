// POST /api/v  {p: ruta, r: referrer} -> cuenta una visita (anónima: sin cookies, sin IP).
import { db, hoy } from "../../lib/admin.js";

export async function onRequestPost({ request, env }) {
  try {
    const b = JSON.parse((await request.text()).slice(0, 2000) || "{}");
    let p = String(b.p || "/").split("?")[0].slice(0, 200);
    if (!p.startsWith("/") || p.startsWith("/admin") || p.startsWith("/api")) return new Response(null, { status: 204 });
    let host = "";
    try { host = new URL(b.r).hostname.replace(/^www\./, ""); } catch {}
    if (host === "diariosemilla.es") host = "";
    const D = await db(env);
    const d = hoy();
    const q = [D.prepare("INSERT INTO views (day, path, n) VALUES (?, ?, 1) ON CONFLICT(day, path) DO UPDATE SET n = n + 1").bind(d, p)];
    q.push(D.prepare("INSERT INTO refs (day, host, n) VALUES (?, ?, 1) ON CONFLICT(day, host) DO UPDATE SET n = n + 1").bind(d, host || "(directo)"));
    await D.batch(q);
  } catch (e) {
    console.log("v", e);
  }
  return new Response(null, { status: 204 });
}
