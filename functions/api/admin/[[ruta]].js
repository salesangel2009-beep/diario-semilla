// API del panel: /api/admin/<ruta>
//   POST login {email,clave} -> entra con contraseña
//   POST enlace {email}      -> manda el enlace mágico (primera vez / contraseña olvidada)
//   POST clave {clave}       -> crea o cambia la contraseña (con sesión)
//   GET  entrar?t=           -> abre sesión y vuelve a /admin/
//   POST salir               -> cierra sesión
//   GET  yo                  -> {email}
//   GET  stats?dias=30       -> visitas, páginas, referencias, suscriptores
//   GET  noticias            -> noticias hechas a mano
//   POST noticias {...}      -> crea una noticia
//   DELETE noticias?slug=    -> la retira
import { json, admins, db, usuario, exigir, pedirEnlace, abrirSesion, crearSesion, cerrarSesion, slugify, hoy,
  guardarClave, tieneClave, comprobarClave, intentos } from "../../../lib/admin.js";
import { BASE } from "../../../lib/newsletter.js";

export async function onRequest({ request, env, params }) {
  const ruta = (params.ruta || []).join("/");
  const url = new URL(request.url);
  const m = request.method;
  try {
    if (ruta === "login" && m === "POST") {
      const { email, clave } = await request.json().catch(() => ({}));
      const e = String(email || "").trim().toLowerCase(), c = String(clave || "");
      const mal = json({ ok: false, error: "Correo o contraseña incorrectos." }, 401);
      if (!admins(env).includes(e) || !c) return mal;
      if ((await intentos(env, e, false)) >= 8) return json({ ok: false, error: "Demasiados intentos. Espera 15 minutos o entra con un enlace al correo." }, 429);
      if (!(await comprobarClave(env, e, c))) { await intentos(env, e, true); return mal; }
      await env.NEWSLETTER.delete("intentos:" + e);
      return json({ ok: true }, 200, { "set-cookie": await crearSesion(env, e) });
    }
    if (ruta === "enlace" && m === "POST") {
      const { email } = await request.json().catch(() => ({}));
      const e = String(email || "").trim().toLowerCase();
      if (admins(env).includes(e)) await pedirEnlace(env, e);
      // misma respuesta siempre: no revela qué correos tienen acceso
      return json({ ok: true });
    }
    if (ruta === "entrar" && m === "GET") {
      const cookie = await abrirSesion(env, url.searchParams.get("t") || "");
      if (!cookie) return Response.redirect(`${BASE}/admin/?caducado=1`, 302);
      return new Response(null, { status: 302, headers: { location: `${BASE}/admin/`, "set-cookie": cookie } });
    }
    if (ruta === "salir" && m === "POST") {
      return json({ ok: true }, 200, { "set-cookie": await cerrarSesion(request, env) });
    }
    if (ruta === "yo") {
      const email = await usuario(request, env);
      return json({ ok: !!email, email, tieneClave: email ? await tieneClave(env, email) : false });
    }

    const { email, error } = await exigir(request, env);
    if (error) return error;

    if (ruta === "clave" && m === "POST") {
      const { clave } = await request.json().catch(() => ({}));
      const c = String(clave || "");
      if (c.length < 10) return json({ ok: false, error: "La contraseña debe tener al menos 10 caracteres." }, 400);
      if (c.length > 200) return json({ ok: false, error: "Contraseña demasiado larga." }, 400);
      await guardarClave(env, email, c);
      return json({ ok: true });
    }

    const D = await db(env);

    if (ruta === "stats" && m === "GET") {
      const dias = Math.min(Math.max(parseInt(url.searchParams.get("dias") || "30", 10) || 30, 1), 365);
      const desde = new Date(Date.now() - (dias - 1) * 864e5).toISOString().slice(0, 10);
      const [porDia, paginas, refs, total] = await D.batch([
        D.prepare("SELECT day, SUM(n) AS n FROM views WHERE day >= ? GROUP BY day ORDER BY day").bind(desde),
        D.prepare("SELECT path, SUM(n) AS n FROM views WHERE day >= ? GROUP BY path ORDER BY n DESC LIMIT 25").bind(desde),
        D.prepare("SELECT host, SUM(n) AS n FROM refs WHERE day >= ? GROUP BY host ORDER BY n DESC LIMIT 15").bind(desde),
        D.prepare("SELECT SUM(n) AS n FROM views WHERE day = ?").bind(hoy()),
      ]);
      let activos = 0, pendientes = 0, cursor;
      do {
        const l = await env.NEWSLETTER.list({ prefix: "sub:", cursor });
        for (const k of l.keys) (k.metadata?.estado === "activo" ? activos++ : pendientes++);
        cursor = l.list_complete ? null : l.cursor;
      } while (cursor);
      const envio = await env.NEWSLETTER.get("envio:" + hoy());
      return json({
        ok: true, dias, hoy: total.results[0]?.n || 0,
        porDia: porDia.results, paginas: paginas.results, refs: refs.results,
        suscriptores: { activos, pendientes }, newsletterHoy: envio,
      });
    }

    if (ruta === "noticias" && m === "GET") {
      const r = await D.prepare("SELECT slug, data, autor, creado FROM manual WHERE borrado = 0 ORDER BY creado DESC LIMIT 200").all();
      return json({ ok: true, noticias: r.results.map((x) => ({ ...JSON.parse(x.data), autor: x.autor, creado: x.creado })) });
    }

    if (ruta === "noticias" && m === "POST") {
      const b = await request.json().catch(() => ({}));
      const txt = (v, n) => String(v || "").replace(/\s+/g, " ").trim().slice(0, n);
      const titulo = txt(b.titulo, 160), entradilla = txt(b.entradilla, 400);
      const cuerpo = String(b.cuerpo || "").split(/\n\s*\n/).map((p) => p.replace(/\s+/g, " ").trim()).filter(Boolean).slice(0, 40);
      if (titulo.length < 15) return json({ ok: false, error: "El titular es demasiado corto." }, 400);
      if (entradilla.length < 30) return json({ ok: false, error: "La entradilla es demasiado corta." }, 400);
      if (cuerpo.length < 2) return json({ ok: false, error: "Escribe al menos dos párrafos (sepáralos con una línea en blanco)." }, 400);
      const okUrl = (u) => (/^https:\/\/[^\s"'<>]+$/.test(u || "") ? u : "");
      let slug = slugify(b.slug || titulo) || "noticia";
      if (await D.prepare("SELECT 1 FROM manual WHERE slug = ?").bind(slug).first()) slug += "-" + Date.now().toString(36).slice(-4);
      const ahora = new Date().toISOString().replace(/\.\d+Z$/, "+00:00");
      const art = {
        slug, titulo, entradilla, cuerpo,
        meta: txt(b.meta || entradilla, 160),
        etiquetas: String(b.etiquetas || "").split(",").map((t) => txt(t, 40)).filter(Boolean).slice(0, 6),
        img: okUrl(b.img) || null,
        fuente: txt(b.fuente, 80), fuente_url: okUrl(b.fuente_url),
        firma: txt(b.firma, 80),
        when: ahora, publicado: ahora, manual: true,
      };
      await D.prepare("INSERT INTO manual (slug, data, autor, creado) VALUES (?, ?, ?, ?)").bind(slug, JSON.stringify(art), email, ahora).run();
      return json({ ok: true, slug, url: `${BASE}/noticias/${slug}/` });
    }

    if (ruta === "noticias" && m === "DELETE") {
      const slug = url.searchParams.get("slug") || "";
      await D.prepare("UPDATE manual SET borrado = 1 WHERE slug = ?").bind(slug).run();
      return json({ ok: true });
    }

    return json({ ok: false, error: "No encontrado." }, 404);
  } catch (e) {
    return json({ ok: false, error: String(e.message || e) }, 500);
  }
}
