"use strict";
/* Mide cuánto se usa cada sección, para el panel Estadísticas. Solo cuenta con la
   pestaña visible y actividad reciente. No envía quién es: cada visita es un código al azar. */

const SECCION_USO = { inicio: "sisbot", epis3d: "episi3d", registro: "ajustes" };
const PAUSA_USO = 2 * 60_000, NUEVA_VISITA = 30 * 60_000;
let segundosUso = {}, ultimaAccion = Date.now();

function visitaUso(nueva = false) {
  const crear = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
  try {
    let v = nueva ? null : sessionStorage.getItem("sisbot-visita");
    if (!v) sessionStorage.setItem("sisbot-visita", (v = crear()));
    return v;
  } catch { return (visitaUso.memoria = (!nueva && visitaUso.memoria) || crear()); }
}

async function enviarUso() {
  if (!cuenta || !Object.keys(segundosUso).length) return;
  const segundos = segundosUso;
  segundosUso = {};
  try {
    await fetch("/api/uso", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ visita: visitaUso(), segundos }) });
  } catch { /* sin conexión: se pierde ese tramo */ }
}

for (const t of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) addEventListener(t, () => {
  if (Date.now() - ultimaAccion > NUEVA_VISITA) { enviarUso(); visitaUso(true); }
  ultimaAccion = Date.now();
}, { passive: true });

setInterval(() => {
  const s = SECCION_USO[document.body.dataset.pantalla];
  if (s && cuenta && !document.hidden && Date.now() - ultimaAccion < PAUSA_USO) segundosUso[s] = (segundosUso[s] || 0) + 1;
}, 1000);
setInterval(enviarUso, 30_000);
document.addEventListener("visibilitychange", () => { if (document.hidden) enviarUso(); });
addEventListener("pagehide", enviarUso);
