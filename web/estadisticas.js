"use strict";
/* Panel Estadísticas del administrador: datos de todos los usuarios, sin nombres.
   Usa nodo, cuantos, pedir y leerRespuesta de archivos.js, y markdown de app.js. */

let preguntas = [], verResueltas = false;

function avisarEn(id, texto, mal = false) {
  const a = $(id);
  a.textContent = texto; a.hidden = !texto; a.classList.toggle("mal", mal);
}
const avisarPreguntas = (texto, mal) => avisarEn("#aviso-preguntas", texto, mal);
const enviarAdmin = async (ruta, datos) => leerRespuesta(await pedir(ruta, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos),
}));

async function cargarEstadisticas() {
  avisarEn("#aviso-estadisticas", ""); avisarPreguntas("");
  enviarUso();
  try {
    const d = await leerRespuesta(await pedir("/api/admin/estadisticas"));
    preguntas = d.preguntas;
    pintarUso(d.uso); pintarDias(d.dias); pintarFrecuentes(d.frecuentes); pintarPreguntas();
  } catch (e) { avisarEn("#aviso-estadisticas", e.message, true); }
}

/* ================= Etiqueta flotante de los gráficos ================= */
const globo = nodo("div", "globo");
globo.hidden = true; globo.setAttribute("aria-hidden", "true");
document.body.append(globo);
function conGlobo(marca, lineas) {
  const mostrar = () => {
    globo.replaceChildren(...lineas.map((t, i) => nodo(i ? "span" : "b", "", t)));
    globo.hidden = false;
    const r = marca.getBoundingClientRect(), g = globo.getBoundingClientRect();
    globo.style.left = `${Math.max(8, Math.min(innerWidth - g.width - 8, r.left + r.width / 2 - g.width / 2))}px`;
    globo.style.top = `${Math.max(8, r.top - g.height - 8)}px`;
  };
  for (const t of ["pointerenter", "focus"]) marca.addEventListener(t, mostrar);
  for (const t of ["pointerleave", "blur"]) marca.addEventListener(t, () => { globo.hidden = true; });
}

/* ================= Tiempo promedio de uso ================= */
const PARTES_USO = [["sisbot", "Chat con SISBOT"], ["episi3d", "EPISI 3D"], ["ajustes", "Historial y ajustes"]];
function duracion(s) {
  s = Math.round(s);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60), h = Math.floor(m / 60);
  return h ? `${h} h ${m % 60} min` : m < 10 && s % 60 ? `${m} min ${s % 60} s` : `${Math.round(s / 60)} min`;
}

function pintarUso({ visitas, dias, secciones }) {
  const total = PARTES_USO.reduce((s, [k]) => s + secciones[k], 0);
  $("#uso-sub").textContent = visitas ? `Promedio de ${cuantos(visitas, "visita", "visitas")} en los últimos ${dias} días.` : `Últimos ${dias} días.`;
  $("#uso-total").textContent = total ? duracion(total) : "0 min";
  const NS = "http://www.w3.org/2000/svg", svg = $("#uso-grafico"), R = 80, vuelta = 2 * Math.PI * R;
  const aro = (clase, largo, inicio) => {
    const c = document.createElementNS(NS, "circle");
    for (const [k, v] of Object.entries({ cx: 100, cy: 100, r: R, class: clase, "stroke-dasharray": `${largo} ${vuelta}`, "stroke-dashoffset": -inicio })) c.setAttribute(k, v);
    return c;
  };
  svg.replaceChildren(aro("base", vuelta, 0));
  const visibles = PARTES_USO.filter(([k]) => secciones[k] > 0), hueco = visibles.length > 1 ? 2.5 : 0;
  let desde = 0;
  for (const [k, nombre] of visibles) {
    const largo = (secciones[k] / total) * vuelta;
    const c = aro(`parte uso-${k}`, Math.max(1, largo - hueco), desde);
    conGlobo(c, [duracion(secciones[k]), nombre]);
    svg.append(c);
    desde += largo;
  }
  $("#uso-leyenda").replaceChildren(...PARTES_USO.map(([k, nombre]) => {
    const li = nodo("li"), texto = nodo("span", "", nombre);
    li.append(nodo("i", `uso-${k}`), texto, nodo("b", "", duracion(secciones[k])), nodo("small", "", `${total ? Math.round((secciones[k] / total) * 100) : 0} %`));
    return li;
  }));
}

/* ================= Preguntas por día ================= */
function pintarDias(dias) {
  const fecha = (d, o) => new Date(`${d}T12:00:00`).toLocaleDateString("es-PE", o);
  const suma = (k) => dias.reduce((s, d) => s + d[k], 0), bien = suma("respondidas"), todas = bien + suma("sin_respuesta");
  $("#dias-sub").textContent = todas
    ? `${cuantos(todas, "pregunta", "preguntas")} en ${dias.length} días. SISBOT respondió el ${Math.round((bien / todas) * 100)} %.`
    : `Aún no hay preguntas en los últimos ${dias.length} días.`;
  const maximo = Math.max(...dias.map((d) => d.respondidas + d.sin_respuesta));
  const base = 10 ** Math.floor(Math.log10(Math.max(maximo, 1)));
  const tope = Math.max(4, [1, 2, 4, 6, 8, 10].map((n) => n * base).find((n) => n >= maximo));
  $("#dias-eje").replaceChildren(...[tope, tope / 2, 0].map((n) => nodo("span", "", n)));
  $("#dias-barras").replaceChildren(...dias.map((d, i) => {
    const total = d.respondidas + d.sin_respuesta, col = nodo("div", "dia"), pila = nodo("div", "pila");
    col.tabIndex = 0; col.setAttribute("role", "img");
    const dia = fecha(d.dia, { weekday: "long", day: "numeric", month: "long" });
    col.setAttribute("aria-label", `${dia}: ${d.respondidas} respondidas, ${d.sin_respuesta} sin respuesta`);
    for (const [k, clase] of [["sin_respuesta", "mala"], ["respondidas", "buena"]]) if (d[k]) {
      const b = nodo("i", clase); b.style.flexGrow = d[k]; pila.append(b);
    }
    pila.style.height = `${(total / tope) * 100}%`;
    const etiqueta = nodo("span", "", (dias.length - 1 - i) % 3 === 0 ? fecha(d.dia, { day: "numeric", month: "short" }).replace(".", "") : "");
    const zona = nodo("div", "zona"); zona.append(pila); col.append(zona, etiqueta);
    conGlobo(col, [cuantos(total, "pregunta", "preguntas"), dia, `${d.respondidas} respondidas, ${d.sin_respuesta} sin respuesta`]);
    return col;
  }));
  $("#dias-tabla").replaceChildren(...[...dias].reverse().map((d) => {
    const tr = nodo("tr");
    tr.append(nodo("td", "", fecha(d.dia, { day: "numeric", month: "long" })), nodo("td", "", d.respondidas), nodo("td", "", d.sin_respuesta));
    return tr;
  }));
}

/* ================= Preguntas frecuentes ================= */
function pintarFrecuentes(lista) {
  const maximo = lista[0]?.veces || 1;
  $("#limpiar-frecuentes").hidden = !lista.length;
  $("#frecuentes").replaceChildren(...(lista.length ? lista.map((p) => {
    const li = nodo("li"), barra = nodo("i"), pista = nodo("div", "pista");
    if (p.contexto) li.append(nodo("small", "", `Después de preguntar: ${p.contexto}`));
    barra.style.width = `${(p.veces / maximo) * 100}%`;
    pista.append(barra);
    li.append(nodo("span", "", p.pregunta), nodo("b", "", cuantos(p.veces, "vez", "veces")), pista);
    return li;
  }) : [nodo("li", "history-empty", "Aquí verás lo que más le preguntan a SISBOT.")]));
}

/* ================= Preguntas sin respuesta ================= */
function pintarPreguntas() {
  const resueltas = preguntas.filter((p) => p.resuelta), pendientes = preguntas.filter((p) => !p.resuelta);
  for (const [id, lista, activa] of [["#ver-pendientes", pendientes, !verResueltas], ["#ver-resueltas", resueltas, verResueltas]]) {
    $(id).setAttribute("aria-pressed", String(activa));
    $(`${id} b`).textContent = lista.length;
  }
  const lista = verResueltas ? resueltas : pendientes;
  $("#preguntas").replaceChildren(...(lista.length ? lista.map(filaPregunta) : [nodo("li", "history-empty", verResueltas
    ? "Aún no has marcado ninguna pregunta como resuelta."
    : "No hay preguntas pendientes. Cuando SISBOT no sepa responder algo, aparecerá aquí.")]));
}

function filaPregunta(p) {
  const li = nodo("li", "doc pregunta"), info = nodo("div"), detalle = nodo("small");
  detalle.append(nodo("b", "", cuantos(p.veces, "vez", "veces")), `, la última el ${new Date(p.ultima).toLocaleDateString("es-PE", { day: "numeric", month: "long" })}`);
  if (p.contexto) info.append(nodo("small", "antes", `Después de preguntar: ${p.contexto}`));
  info.append(nodo("strong", "", p.pregunta), detalle);

  const botones = nodo("div", "doc-botones"), prueba = nodo("div", "prueba");
  prueba.hidden = true; prueba.setAttribute("role", "status");
  const boton = (texto, accion, clase) => {
    const b = nodo("button", clase, texto);
    b.type = "button";
    b.setAttribute("aria-label", `${texto}: ${p.pregunta}`);
    b.addEventListener("click", () => accion(b));
    botones.append(b);
  };
  boton("Probar de nuevo", (b) => probarPregunta(b, p, prueba));
  boton(p.resuelta ? "Volver a pendientes" : "Marcar resuelta", (b) => cambiarPregunta(b, p, p.resuelta ? "reabrir" : "resolver"));
  boton("Eliminar", (b) => { if (confirm(`¿Eliminar "${p.pregunta}" de la lista?`)) cambiarPregunta(b, p, "eliminar"); }, "peligro");
  li.append(info, botones, prueba);
  return li;
}

async function cambiarPregunta(boton, p, accion) {
  boton.disabled = true;
  try {
    preguntas = (await enviarAdmin("/api/admin/preguntas", { id: p.id, accion })).preguntas;
    pintarPreguntas();
    avisarPreguntas("");
  } catch (e) { boton.disabled = false; avisarPreguntas(e.message, true); }
}

async function probarPregunta(boton, p, caja) {
  boton.disabled = true;
  caja.hidden = false; caja.className = "prueba"; caja.textContent = "SISBOT está buscando la respuesta…";
  try {
    const r = await enviarAdmin("/api/admin/probar", { id: p.id });
    caja.classList.toggle("sabe", r.supo);
    const texto = nodo("div");
    texto.innerHTML = markdown(r.respuesta);      // markdown() escapa el HTML
    caja.replaceChildren(nodo("strong", "", r.supo
      ? "Ahora responde esto. Si está bien, márcala como resuelta."
      : "Todavía no sabe. Sube un PDF que hable de este tema y vuelve a probar."), ...(r.supo ? [texto] : []));
  } catch (e) { caja.textContent = e.message; }
  boton.disabled = false;
}

$("#ver-pendientes").addEventListener("click", () => { verResueltas = false; pintarPreguntas(); });
$("#ver-resueltas").addEventListener("click", () => { verResueltas = true; pintarPreguntas(); });
$("#actualizar-estadisticas").addEventListener("click", cargarEstadisticas);
$("#limpiar-frecuentes").addEventListener("click", async (e) => {
  if (!confirm("¿Borrar todas las preguntas frecuentes y empezar de cero? No se puede deshacer. Los demás paneles no cambian.")) return;
  e.target.disabled = true;
  try {
    pintarFrecuentes((await enviarAdmin("/api/admin/limpiar-frecuentes", {})).frecuentes);
    avisarEn("#aviso-estadisticas", "Preguntas frecuentes en cero.");
  } catch (error) { avisarEn("#aviso-estadisticas", error.message, true); }
  e.target.disabled = false;
});
$("#ir-subir").addEventListener("click", () => mostrarVista("archivos"));
