"use strict";
/* Panel del administrador: lo que sabe SISBOT y carga de PDF.
   Usa $, pedirCuenta, cerrarCuenta y cuenta de app.js. El servidor revisa el permiso en cada llamada. */

const MAX_PDF = 30 * 1024 * 1024;
const ventana = $("#ventana");
let documentos = [];
let borrador = null;         // vista previa pendiente de aprobar
let procesando = false;

const paginas = (f) => (f.pagina_inicio == null ? "" : f.pagina_fin && f.pagina_fin !== f.pagina_inicio
  ? `Páginas ${f.pagina_inicio} a ${f.pagina_fin}` : `Página ${f.pagina_inicio}`);
const cuantos = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const nodo = (tipo, clase, texto) => { const n = document.createElement(tipo); if (clase) n.className = clase; if (texto != null) n.textContent = texto; return n; };

function avisar(texto, mal = false) {
  const a = $("#aviso-archivos");
  a.textContent = texto; a.hidden = !texto; a.classList.toggle("mal", mal);
}

async function leerRespuesta(r) {
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) { cerrarCuenta(datos.error); throw new Error(datos.error); }
  if (!r.ok) throw new Error(datos.error || `Error del servidor (${r.status}).`);
  return datos;
}
const SIN_SERVIDOR = "No se pudo conectar con el servidor. ¿Está ejecutándose servidor.py?";
const pedir = (ruta, opciones) => fetch(ruta, { cache: "no-store", ...opciones }).catch(() => { throw new Error(SIN_SERVIDOR); });

/* ================= Lista de documentos ================= */
async function cargarDocumentos() {
  try {
    pintarDocumentos((await leerRespuesta(await pedir("/api/admin/documentos"))).documentos);
  } catch (e) {
    $("#resumen-docs").textContent = e.message;
  }
}

function pintarDocumentos(lista) {
  documentos = lista;
  const activos = lista.filter((d) => d.activo);
  const total = activos.reduce((s, d) => s + d.fragmentos, 0);
  $("#resumen-docs").textContent = `${cuantos(activos.length, "documento activo", "documentos activos")}, ${cuantos(total, "fragmento", "fragmentos")} de información.`;
  $("#docs").replaceChildren(...lista.map(filaDocumento));
}

function filaDocumento(d) {
  const li = nodo("li", `doc${d.activo ? "" : " inactivo"}`);
  const info = nodo("div");
  const detalle = nodo("small");
  if (d.subido) {
    detalle.append(nodo("span", "nuevo", "PDF subido"), ` el ${new Date(d.fecha).toLocaleDateString("es-PE")}, `);
  } else if (d.tipo) detalle.append(`${d.tipo}, `);
  detalle.append(cuantos(d.fragmentos, "fragmento", "fragmentos"));
  if (!d.activo) detalle.append(". ", nodo("b", "", "Desactivado: SISBOT no lo usa"));
  info.append(nodo("strong", "", d.titulo), detalle);

  const botones = nodo("div", "doc-botones");
  const boton = (texto, accion, clase) => {
    const b = nodo("button", clase, texto);
    b.type = "button";
    b.setAttribute("aria-label", `${texto}: ${d.titulo}`);
    b.addEventListener("click", () => accion(b));
    botones.append(b);
  };
  boton("Ver", () => verDocumento(d));
  boton(d.activo ? "Desactivar" : "Activar", (b) => cambiar(b, "/api/admin/estado", { id: d.id, activo: !d.activo },
    d.activo ? `SISBOT ya no usará "${d.titulo}". Puedes volver a activarlo cuando quieras.` : `SISBOT vuelve a usar "${d.titulo}".`));
  if (d.subido) boton("Eliminar", (b) => {
    if (confirm(`¿Eliminar "${d.titulo}" para siempre? Si solo quieres que SISBOT deje de usarlo, desactívalo.`))
      cambiar(b, "/api/admin/eliminar", { id: d.id }, `Se eliminó "${d.titulo}".`);
  }, "peligro");
  li.append(info, botones);
  return li;
}

async function cambiar(boton, ruta, datos, mensaje) {
  boton.disabled = true;
  try {
    const r = await pedir(ruta, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
    pintarDocumentos((await leerRespuesta(r)).documentos);
    avisar(mensaje);
  } catch (e) {
    boton.disabled = false;
    avisar(e.message, true);
  }
}

/* ================= Ventana: ver un documento o revisar un PDF ================= */
function abrirVentana({ titulo, sub, fragmentos, revisar = false, avisos = [] }) {
  $("#ventana-titulo").textContent = titulo;
  $("#ventana-sub").textContent = sub;
  $("#ventana-datos").hidden = !revisar;
  $("#ventana-agregar").hidden = !revisar;
  $("#ventana-cerrar").textContent = revisar ? "Cancelar" : "Cerrar";
  $("#ventana-avisos").replaceChildren(...avisos.map((a) => nodo("li", "", a)));
  estadoVentana("");
  $("#fragmentos").replaceChildren(...fragmentos.map((f, i) => {
    const li = nodo("li");
    if (revisar) {
      const etiqueta = nodo("label"), marca = nodo("input");
      marca.type = "checkbox"; marca.checked = true; marca.dataset.indice = i;
      marca.addEventListener("change", () => { li.classList.toggle("fuera", !marca.checked); contarMarcados(); });
      etiqueta.append(marca, paginas(f) || "Incluir");
      li.append(etiqueta);
    } else if (paginas(f)) li.append(nodo("span", "", paginas(f)));
    li.append(nodo("p", "", f.texto));
    return li;
  }));
  ventana.showModal();
  $("#fragmentos").scrollTop = 0;
}

function estadoVentana(texto, mal = false) {
  $("#ventana-estado").textContent = texto;
  $("#ventana-estado").classList.toggle("mal", mal);
}

const desmarcados = () => [...document.querySelectorAll("#fragmentos input:not(:checked)")].map((m) => +m.dataset.indice);
function contarMarcados() {
  const n = borrador.fragmentos.length - desmarcados().length;
  estadoVentana(`Se agregarán ${cuantos(n, "fragmento", "fragmentos")}.`);
  $("#ventana-agregar").disabled = n === 0;
}

async function verDocumento(d) {
  try {
    const datos = await leerRespuesta(await pedir(`/api/admin/fragmentos?id=${encodeURIComponent(d.id)}`));
    abrirVentana({ titulo: datos.titulo, sub: `${cuantos(datos.fragmentos.length, "fragmento", "fragmentos")} que SISBOT usa para responder.`, fragmentos: datos.fragmentos });
  } catch (e) { avisar(e.message, true); }
}

/* ================= Subir un PDF ================= */
async function leerPdf(archivo) {
  if (!archivo || procesando) return;
  avisar("");
  if (!/\.pdf$/i.test(archivo.name)) { avisar("Solo se aceptan archivos PDF.", true); return; }
  if (archivo.size > MAX_PDF) { avisar("El PDF pesa más de 30 MB.", true); return; }
  procesando = true;
  $("#zona-pdf").classList.add("ocupada"); $("#pdf").disabled = true;
  $("#zona-texto").textContent = `Leyendo ${archivo.name}…`;
  try {
    const r = await pedir("/api/admin/pdf", {
      method: "POST", headers: { "Content-Type": "application/pdf", "X-Nombre": encodeURIComponent(archivo.name) }, body: archivo,
    });
    borrador = await leerRespuesta(r);
    if (cuenta) revisarPdf();
  } catch (e) {
    avisar(e.message, true);
  } finally {
    procesando = false;
    $("#zona-pdf").classList.remove("ocupada"); $("#pdf").disabled = false; $("#pdf").value = "";
    $("#zona-texto").textContent = "Elige un PDF o arrástralo aquí";
  }
}

function revisarPdf() {
  const opciones = documentos.filter((d) => d.activo).map((d) => new Option(d.titulo, d.id));
  $("#doc-reemplaza").replaceChildren(new Option("No, es información nueva", ""), ...opciones);
  $("#doc-titulo").value = borrador.titulo;
  abrirVentana({
    titulo: "Revisa antes de agregar", revisar: true, avisos: borrador.avisos, fragmentos: borrador.fragmentos,
    sub: `${cuantos(borrador.paginas, "página", "páginas")}. Desmarca lo que no quieras que SISBOT use.`,
  });
  contarMarcados();
}

function bloquearVentana(si) {
  procesando = si;
  for (const c of ventana.querySelectorAll("input, select, button")) c.disabled = si;
  $("#ventana-avance").hidden = !si;
}

$("#form-ventana").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (procesando || !borrador) return;
  const datos = { borrador: borrador.borrador, titulo: $("#doc-titulo").value.trim(), excluir: desmarcados(), reemplaza: $("#doc-reemplaza").value || null };
  if (!datos.titulo) { estadoVentana("Escribe un nombre para el documento.", true); $("#doc-titulo").focus(); return; }
  bloquearVentana(true);
  $("#ventana-avance").removeAttribute("value");
  estadoVentana("Convirtiendo en información…");
  let fin = null;
  try {
    const r = await pedir("/api/admin/aprobar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
    if (!r.ok) await leerRespuesta(r);
    const lector = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let resto = "";
    for (;;) {
      const { value, done } = await lector.read();
      if (done) break;
      const lineas = (resto + value).split("\n");
      resto = lineas.pop();
      for (const ev of lineas.filter(Boolean).map((l) => JSON.parse(l))) {
        if (ev.tipo === "avance") {
          $("#ventana-avance").value = ev.hechos / ev.total;
          estadoVentana(ev.hechos < ev.total ? `Convirtiendo: ${ev.hechos} de ${ev.total} fragmentos` : "Guardando…");
        } else if (ev.tipo === "error") throw new Error(ev.error);
        else if (ev.tipo === "fin") fin = ev;
      }
    }
    if (!fin) throw new Error("Se cortó la conexión. Cierra esta ventana y revisa en la lista si se agregó.");
    bloquearVentana(false);
    borrador = null;
    ventana.close();
    pintarDocumentos(fin.documentos);
    avisar(`Listo: SISBOT ya responde con "${fin.titulo}" (${cuantos(fin.fragmentos, "fragmento", "fragmentos")}).`);
  } catch (error) {
    bloquearVentana(false);
    estadoVentana(error instanceof TypeError ? SIN_SERVIDOR : error.message, true);
  }
});

$("#ventana-cerrar").addEventListener("click", () => ventana.close());
ventana.addEventListener("cancel", (e) => { if (procesando) e.preventDefault(); });
ventana.addEventListener("close", () => { borrador = null; });
// Escape dentro de la ventana solo la cierra; no vuelve al menú.
ventana.addEventListener("keydown", (e) => { if (e.key === "Escape") e.stopPropagation(); });

$("#pdf").addEventListener("change", (e) => leerPdf(e.target.files[0]));
const zona = $("#zona-pdf");
for (const t of ["dragenter", "dragover"]) zona.addEventListener(t, (e) => { e.preventDefault(); zona.classList.add("encima"); });
for (const t of ["dragleave", "drop"]) zona.addEventListener(t, () => zona.classList.remove("encima"));
zona.addEventListener("drop", (e) => { e.preventDefault(); leerPdf(e.dataTransfer.files[0]); });
// Si el PDF cae fuera del recuadro, el navegador no debe abrirlo y salir de SISBOT.
for (const t of ["dragover", "drop"]) addEventListener(t, (e) => e.preventDefault());
