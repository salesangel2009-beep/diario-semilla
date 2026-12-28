// Una sola dirección para Google: todo lo que llegue por pages.dev o www va a diariosemilla.es (301).
const CANON = "diariosemilla.es";

export async function onRequest({ request, next }) {
  const url = new URL(request.url);
  const host = url.hostname;
  // Solo el dominio de producción de Pages y www; las vistas previas (xxxx.diario-semilla.pages.dev) no se tocan
  if (host === "www." + CANON || host === "diario-semilla.pages.dev") {
    url.hostname = CANON;
    url.protocol = "https:";
    url.port = "";
    return Response.redirect(url.toString(), 301);
  }
  return next();
}
