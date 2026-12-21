"use strict";

/* ================= Estado y almacenamiento ================= */
const CLAVE_CONVERSACIONES = "sisbot-conversaciones";
const MAX_CONVERSACIONES = 50;
const TURNOS_CONTEXTO = 6;

const $ = (sel) => document.querySelector(sel);

const el = {
  scroll: $("#scroll"),
  welcome: $("#welcome"),
  messages: $("#messages"),
  header: $(".chat-cabecera"),
  form: $("#composer"),
  input: $("#input"),
  send: $("#send"),
  history: $("#history"),
};

let cuenta = null;        // quién inició sesión {id, usuario, nombre}
let conversaciones = [];  // las de esa cuenta en este navegador
let actual = null;        // conversación abierta {id, titulo, fecha, turnos: []}
let enviando = false;

// Cada cuenta tiene su propio historial aunque compartan el navegador.
const claveHistorial = () => `${CLAVE_CONVERSACIONES}:${cuenta.usuario}`;

function cargarConversaciones() {
  try {
    // Las conversaciones de antes del login pasan a la primera cuenta que entra.
    const antiguas = localStorage.getItem(CLAVE_CONVERSACIONES);
    if (antiguas) {
      if (!localStorage.getItem(claveHistorial())) localStorage.setItem(claveHistorial(), antiguas);
      localStorage.removeItem(CLAVE_CONVERSACIONES);
    }
    const datos = JSON.parse(localStorage.getItem(claveHistorial()) || "[]");
    return Array.isArray(datos) ? datos : [];
  } catch {
    return [];
  }
}

function guardarConversaciones() {
  conversaciones = conversaciones.slice(0, MAX_CONVERSACIONES);
  try {
    localStorage.setItem(claveHistorial(), JSON.stringify(conversaciones));
  } catch {
    /* almacenamiento lleno o bloqueado: se sigue funcionando sin guardar */
  }
}

/* ================= Navegación ================= */
// Cambia la sección visible. El paso animado entre login, menú y secciones está en menu.js.
const VISTAS_APP = { inicio: "inicio", epis3d: "epis3d", registro: "registro", archivos: "archivos", estadisticas: "estadisticas", historial: "registro", config: "registro" };

function mostrarVista(nombre) {
  const vista = VISTAS_APP[nombre];
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${vista}`));
  if (vista === "registro") { pintarHistorial(); if (cuenta?.rol === "admin") cargarUsuarios(); }
  if (vista === "archivos") { cargarDocumentos(); window.cargarAprendido?.(); }   // aprender.js
  if (vista === "estadisticas") cargarEstadisticas();
  if (typeof alCambiarVista === "function") alCambiarVista(vista);
  if (vista === "inicio" && matchMedia("(hover: hover)").matches) el.input.focus({ preventScroll: true });
}

/* ================= Entrada y perfil ================= */
const menuPerfil = $("#menu-perfil");
const avatarBtn = $("#avatar-btn");
let sondeoEstado = null;

let modoAdmin = false;      // login en modo administrador

/** POST con JSON. Si el servidor responde con error, lanza su mensaje. */
async function pedirCuenta(ruta, datos = {}) {
  let r;
  try {
    r = await fetch(ruta, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
  } catch {
    throw new Error("No se pudo conectar con el servidor. ¿Está ejecutándose servidor.py?");
  }
  const cuerpo = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(cuerpo.error || `Error del servidor (${r.status}).`);
  return cuerpo;
}

function aplicarNombre(nombre) {
  $("#saludo-nombre").textContent = nombre;
  $("#avatar-inicial").textContent = nombre.charAt(0).toUpperCase();
  $("#menu-nombre").textContent = nombre;
  $("#menu-saludo").textContent = nombre;
  $("#config-nombre").value = nombre;
}

/** Deja lista la aplicación para la cuenta que acaba de entrar. */
function abrirCuenta(usuario) {
  cuenta = usuario;
  conversaciones = cargarConversaciones();
  actual = null;
  el.messages.innerHTML = "";
  el.input.value = "";
  modoChat(false);
  ponerModoAdmin(false);
  ponerRol(usuario.rol);
  aplicarNombre(usuario.nombre);
  $("#menu-usuario").textContent = usuario.usuario;
  revisarEstado();
  clearInterval(sondeoEstado);
  sondeoEstado = setInterval(revisarEstado, 30000);
}

function cerrarCuenta(aviso = "") {
  cuenta = null;
  if ($("#ventana").open) $("#ventana").close();
  menuPerfil.hidden = true;
  avatarBtn.setAttribute("aria-expanded", "false");
  clearInterval(sondeoEstado);
  $("#clave").value = "";
  verClave(false);
  mostrarErrorEntrada(aviso);
  volverALaEntrada()?.then(() => { if (!cuenta) ponerRol(null); });
}

async function salir() {
  await enviarUso();
  try {
    await pedirCuenta("/api/salir");
  } catch (e) {
    alert(`No se pudo cerrar la sesión. ${e.message}`);
    return;
  }
  cerrarCuenta();
}

function mostrarErrorEntrada(texto) {
  $("#entrada-error").textContent = texto;
  $("#entrada-error").hidden = !texto;
}

function verClave(si) {
  $("#clave").type = si ? "text" : "password";
  $("#ver-clave").textContent = si ? "Ocultar" : "Ver";
  $("#ver-clave").setAttribute("aria-pressed", String(si));
}

/** Mismo formulario, pero solo deja entrar a la cuenta de administrador. */
function ponerModoAdmin(si) {
  modoAdmin = si;
  ponerRol(si ? "admin" : null);
  $("#entrada-titulo").textContent = si ? "ADMINISTRADOR" : "SISBOT";
  $("#entrada-lema").textContent = si ? "Gestiona la información de SISBOT" : "El asistente de Ingeniería de Sistemas e Informática";
  $("#usuario").placeholder = si ? "Usuario de administrador" : "Código o correo";
  $("#btn-admin").textContent = si ? "Volver al inicio de sesión normal" : "Entrar como administrador";
  mostrarErrorEntrada("");
}
$("#btn-admin").addEventListener("click", () => {
  const cambiar = () => {
    ponerModoAdmin(!modoAdmin);
    $("#usuario").value = $("#clave").value = "";
    $("#usuario").focus({ preventScroll: true });
  };
  // girarPase está en menu.js: gira la tarjeta sobre su eje y cambia de modo a mitad del giro
  typeof girarPase === "function" ? girarPase(cambiar) : cambiar();
});

$("#ver-clave").addEventListener("click", () => { verClave($("#clave").type === "password"); $("#clave").focus(); });
$("#form-entrada").addEventListener("submit", async (e) => {
  e.preventDefault();
  const boton = $("#btn-entrar");
  if (boton.disabled) return;
  boton.disabled = true;
  mostrarErrorEntrada("");
  try {
    const datos = { usuario: $("#usuario").value.trim(), clave: $("#clave").value };
    if (modoAdmin) datos.admin = true;
    const { usuario } = await pedirCuenta("/api/entrar", datos);
    $("#clave").value = "";
    verClave(false);
    visitaUso(true);
    abrirCuenta(usuario);
    viajarAlMenuDesdeEntrada();
  } catch (error) {
    mostrarErrorEntrada(error.message);
  } finally {
    boton.disabled = false;
  }
});

$("#form-nombre").addEventListener("submit", async (e) => {
  e.preventDefault();
  const nombre = $("#config-nombre").value.trim();
  if (!nombre) return;
  const boton = $("#btn-guardar-nombre");
  try {
    const { usuario } = await pedirCuenta("/api/perfil", { nombre });
    cuenta = usuario;
    aplicarNombre(usuario.nombre);
    boton.textContent = "Guardado";
  } catch (error) {
    boton.textContent = "No se guardó";
    alert(error.message);
  }
  setTimeout(() => { boton.textContent = "Guardar"; }, 1600);
});

avatarBtn.addEventListener("click", () => {
  menuPerfil.hidden = !menuPerfil.hidden;
  avatarBtn.setAttribute("aria-expanded", String(!menuPerfil.hidden));
});
document.addEventListener("click", (e) => {
  if (!menuPerfil.hidden && !e.target.closest(".perfil")) {
    menuPerfil.hidden = true;
    avatarBtn.setAttribute("aria-expanded", "false");
  }
});
$("#btn-cambiar-nombre").addEventListener("click", () => {
  menuPerfil.hidden = true;
  entrarASeccion("registro").then(() => $("#config-nombre").focus());
});
$("#btn-salir").addEventListener("click", salir);

async function revisarEstado() {
  const estado = $("#estado");
  try {
    const r = await fetch("/api/salud", { cache: "no-store" });
    const datos = await r.json();
    estado.className = "estado ok";
    estado.querySelector(".estado-texto").textContent = "En línea";
    $("#config-modo").textContent = datos.descripcion || datos.modo || "—";
  } catch {
    estado.className = "estado caido";
    estado.querySelector(".estado-texto").textContent = "Sin conexión";
  }
}

/* ================= Markdown mínimo y seguro ================= */
function escapar(texto) {
  return texto.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function enLinea(texto) {
  return escapar(texto)
    // Imágenes: solo las fotos locales de web/img (nunca URLs externas)
    .replace(/!\[([^\]]*)\]\((\/img\/[\w.-]+)\)/g, '<img class="foto" src="$2" alt="$1" loading="lazy">')
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
}

function celdas(linea) {
  return linea.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

function markdown(texto) {
  const lineas = texto.replace(/\r/g, "").split("\n");
  const html = [];
  let i = 0;

  while (i < lineas.length) {
    const linea = lineas[i];

    if (!linea.trim()) { i++; continue; }

    // Encabezados
    const h = linea.match(/^(#{1,4})\s+(.*)$/);
    if (h) { html.push(`<h${h[1].length > 2 ? 4 : 3}>${enLinea(h[2])}</h${h[1].length > 2 ? 4 : 3}>`); i++; continue; }

    // Tablas
    if (/^\s*\|.*\|\s*$/.test(linea) && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lineas[i + 1] || "")) {
      const cab = celdas(linea);
      i += 2;
      const filas = [];
      while (i < lineas.length && /^\s*\|.*\|\s*$/.test(lineas[i])) filas.push(celdas(lineas[i++]));
      html.push(
        "<table><thead><tr>" + cab.map((c) => `<th>${enLinea(c)}</th>`).join("") + "</tr></thead><tbody>" +
        filas.map((f) => "<tr>" + f.map((c) => `<td>${enLinea(c)}</td>`).join("") + "</tr>").join("") +
        "</tbody></table>"
      );
      continue;
    }

    // Listas
    const esUl = /^\s*[-*•]\s+/, esOl = /^\s*\d+[.)]\s+/;
    if (esUl.test(linea) || esOl.test(linea)) {
      const tipo = esOl.test(linea) ? "ol" : "ul";
      const patron = tipo === "ol" ? esOl : esUl;
      const items = [];
      while (i < lineas.length && patron.test(lineas[i])) items.push(lineas[i++].replace(patron, ""));
      html.push(`<${tipo}>` + items.map((t) => `<li>${enLinea(t)}</li>`).join("") + `</${tipo}>`);
      continue;
    }

    // Párrafo: líneas seguidas hasta un bloque distinto
    const parrafo = [];
    while (
      i < lineas.length && lineas[i].trim() &&
      !/^(#{1,4})\s/.test(lineas[i]) && !esUl.test(lineas[i]) && !esOl.test(lineas[i]) && !/^\s*\|.*\|\s*$/.test(lineas[i])
    ) parrafo.push(enLinea(lineas[i++]));
    html.push(`<p>${parrafo.join("<br>")}</p>`);
  }
  return html.join("");
}

/* ================= Pintado de mensajes ================= */
function crearMensaje(rol) {
  const msg = document.createElement("div");
  msg.className = `msg ${rol}`;
  if (rol === "bot") {
    const img = document.createElement("img");
    img.src = "logo.svg";
    img.alt = "";
    img.className = "avatar";
    msg.appendChild(img);
  }
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  msg.appendChild(bubble);
  el.messages.appendChild(msg);
  return { msg, bubble };
}

function pintarPregunta(texto) {
  crearMensaje("user").bubble.textContent = texto;
}

function pintarRespuesta(turno) {
  const { msg, bubble } = crearMensaje("bot");
  if (turno.error) {
    msg.classList.add("error");
    bubble.textContent = turno.error;
    return;
  }
  bubble.innerHTML = markdown(turno.respuesta || "");

  if (turno.aulas?.length) {
    const fila = document.createElement("div");
    fila.className = "ver-camino";
    for (const a of turno.aulas) {
      const b = document.createElement("button");
      b.type = "button";
      b.innerHTML = '<svg viewBox="0 0 24 24" class="trazo" aria-hidden="true"><path d="M12 21s7-6.2 7-11.5a7 7 0 1 0-14 0C5 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>';
      b.append(!a.id ? "Abrir el buscador de aulas" : turno.aulas.length > 1 ? `Camino: ${a.nombre}` : "Ver camino en 3D");
      b.addEventListener("click", () => irAlAula(a.id));       // menu.js
      fila.append(b);
    }
    bubble.appendChild(fila);
  }

  if (turno.fuentes && turno.fuentes.length) {
    const det = document.createElement("details");
    det.className = "sources";
    const sum = document.createElement("summary");
    const motor = { api: "API de Claude", guardada: "respuesta guardada, sin costo", local: "modelo local", directa: "respuesta directa", busqueda: "fragmento sin redactar" }[turno.motor];
    sum.textContent = `Fuentes (${turno.fuentes.length})` + (motor ? ` · ${motor}` : "");
    const ol = document.createElement("ol");
    for (const f of turno.fuentes) {
      const li = document.createElement("li");
      li.textContent = f.title || f.source;
      if (f.vigencia_pendiente) {
        const w = document.createElement("span");
        w.className = "warn";
        w.textContent = `⚠ ${f.vigencia || "Vigencia pendiente de verificar"}`;
        li.appendChild(document.createElement("br"));
        li.appendChild(w);
      }
      ol.appendChild(li);
    }
    det.append(sum, ol);
    bubble.appendChild(det);
  }
  const acciones = document.createElement("div");
  acciones.className = "acciones-respuesta";
  bubble.appendChild(acciones);
  if (window.botonEscuchar) botonEscuchar(acciones, turno.respuesta || "");   // voz.js
  if (window.botonAprender) botonAprender(acciones, turno);                   // aprender.js (solo administrador)
}

function pintarEscribiendo() {
  const { msg, bubble } = crearMensaje("bot");
  bubble.innerHTML = '<span class="typing"><i></i><i></i><i></i></span><span class="typing-label">Buscando en los documentos…</span>';
  return msg;
}

function bajar() {
  el.scroll.scrollTop = el.scroll.scrollHeight;
}

function modoChat(activo) {
  el.welcome.hidden = activo;
  el.header.hidden = !activo;
}

function abrirConversacion(conv) {
  actual = conv;
  el.messages.innerHTML = "";
  for (const t of conv.turnos) {
    pintarPregunta(t.pregunta);
    pintarRespuesta(t);
  }
  modoChat(conv.turnos.length > 0);
  mostrarVista("inicio");
  bajar();
}

function nuevaConversacion() {
  if (enviando) return;
  actual = null;
  el.messages.innerHTML = "";
  modoChat(false);
  el.input.value = "";
  ajustarAltura();
  mostrarVista("inicio");
}

/* ================= Envío ================= */
// opciones.voz = {grabacion, transcripcion} (segundos) si la pregunta se dictó: mide cada paso.
async function enviar(texto, opciones = {}) {
  texto = texto.trim();
  if (!texto || enviando) return;

  if (!actual) {
    actual = {
      id: (crypto.randomUUID && crypto.randomUUID()) || String(Date.now()),
      titulo: texto.slice(0, 80),
      fecha: Date.now(),
      turnos: [],
    };
  }
  const conv = actual;
  const duenio = cuenta;
  let sesionVencida = false;

  enviando = true;
  el.send.disabled = true;
  el.input.value = "";
  ajustarAltura();
  modoChat(true);
  pintarPregunta(texto);
  const escribiendo = pintarEscribiendo();
  bajar();

  const historial = conv.turnos
    .filter((t) => !t.error)
    .slice(-TURNOS_CONTEXTO)
    .map((t) => ({ pregunta: t.pregunta, respuesta: t.respuesta }));

  // Respuesta en vivo: el texto aparece mientras el modelo lo escribe.
  let turno;
  let vivo = null;          // burbuja que se va llenando
  let acumulado = "";
  let pintarPendiente = false;
  const label = escribiendo.querySelector(".typing-label");
  const t0 = performance.now();
  let primerTexto = null;

  const pintarVivo = () => {
    pintarPendiente = false;
    if (actual !== conv) return;
    if (!vivo) {
      escribiendo.remove();
      vivo = crearMensaje("bot");
      vivo.msg.classList.add("streaming");
    }
    vivo.bubble.innerHTML = markdown(acumulado);
    bajar();
  };

  const procesar = (ev) => {
    if (ev.tipo === "delta") {
      if (primerTexto === null) primerTexto = performance.now();
      acumulado += ev.texto;
      if (!pintarPendiente) { pintarPendiente = true; requestAnimationFrame(pintarVivo); }
    } else if (ev.tipo === "estado" || ev.tipo === "reinicio") {
      if (ev.tipo === "reinicio") {
        acumulado = "";
        if (vivo) { vivo.msg.remove(); vivo = null; el.messages.appendChild(escribiendo); }
      }
      if (label && ev.texto) label.textContent = ev.texto;
    } else if (ev.tipo === "fin") {
      turno = { pregunta: texto, respuesta: ev.texto || "", fuentes: ev.fuentes || [], motor: ev.motor, aulas: ev.aulas || [] };
    } else if (ev.tipo === "error") {
      turno = { pregunta: texto, error: ev.error || "Ocurrió un error." };
    }
  };

  try {
    const r = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pregunta: texto, historial }),
    });
    if (!r.ok || !r.body) {
      const datos = await r.json().catch(() => ({}));
      sesionVencida = r.status === 401;
      turno = { pregunta: texto, error: datos.error || `Error del servidor (${r.status}).` };
    } else {
      const lector = r.body.getReader();
      const dec = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await lector.read();
        if (done) break;
        buffer += dec.decode(value, { stream: true });
        let salto;
        while ((salto = buffer.indexOf("\n")) >= 0) {
          const linea = buffer.slice(0, salto).trim();
          buffer = buffer.slice(salto + 1);
          if (linea) { try { procesar(JSON.parse(linea)); } catch { /* línea incompleta */ } }
        }
      }
      if (buffer.trim()) { try { procesar(JSON.parse(buffer)); } catch { /* ignorar */ } }
      if (!turno) turno = { pregunta: texto, error: "La respuesta se interrumpió. Inténtalo de nuevo." };
    }
  } catch {
    turno = { pregunta: texto, error: "No se pudo conectar con el servidor. ¿Está ejecutándose servidor.py?" };
  }

  if (vivo) vivo.msg.remove();   // se reemplaza por la versión final (citas y fuentes)
  escribiendo.remove();
  enviando = false;
  el.send.disabled = false;
  if (cuenta?.id !== duenio.id) return;     // cerró sesión mientras esperaba
  if (sesionVencida) { cerrarCuenta(turno.error); return; }
  conv.turnos.push(turno);
  conv.fecha = Date.now();
  conversaciones = [conv, ...conversaciones.filter((c) => c.id !== conv.id)];
  guardarConversaciones();

  // Si el usuario cambió de conversación mientras esperaba, no se pinta aquí.
  if (opciones.voz) {
    const s = (ms) => `${(ms / 1000).toFixed(2)} s`;
    console.info(
      `[voz] Hablaste ${opciones.voz.grabacion.toFixed(1)} s · Whisper ${opciones.voz.transcripcion.toFixed(2)} s · ` +
      `primer texto ${primerTexto === null ? "-" : s(primerTexto - t0)} · respuesta completa ${s(performance.now() - t0)}`
    );
  }

  if (actual === conv) {
    pintarRespuesta(turno);
    bajar();
    if (opciones.voz && !turno.error && window.leerEnVoz) leerEnVoz(turno.respuesta);   // voz.js
  }
  el.input.focus();
}

el.form.addEventListener("submit", (e) => {
  e.preventDefault();
  enviar(el.input.value);
});

el.input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    enviar(el.input.value);
  }
});

function ajustarAltura() {
  el.input.style.height = "auto";
  el.input.style.height = `${Math.min(el.input.scrollHeight, 140)}px`;
}
el.input.addEventListener("input", ajustarAltura);

document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => enviar(c.dataset.q)));
$("#btn-nueva").addEventListener("click", nuevaConversacion);

/* ================= Historial ================= */
const formatoFecha = new Intl.DateTimeFormat("es-PE", { dateStyle: "medium", timeStyle: "short" });

function pintarHistorial() {
  el.history.innerHTML = "";
  $("#btn-borrar-todo").hidden = conversaciones.length === 0;

  if (!conversaciones.length) {
    const li = document.createElement("li");
    li.className = "history-empty";
    li.textContent = "Aún no tienes conversaciones. Haz tu primera pregunta en SISBOT.";
    el.history.appendChild(li);
    return;
  }

  for (const conv of conversaciones) {
    const li = document.createElement("li");
    li.className = "history-item";

    const abrir = document.createElement("button");
    abrir.className = "history-open";
    const titulo = document.createElement("strong");
    titulo.textContent = conv.titulo;
    const info = document.createElement("small");
    const n = conv.turnos.length;
    info.textContent = `${formatoFecha.format(new Date(conv.fecha))} · ${n} ${n === 1 ? "pregunta" : "preguntas"}`;
    abrir.append(titulo, info);
    abrir.addEventListener("click", () => { if (!enviando) abrirConversacion(conv); });

    const borrar = document.createElement("button");
    borrar.className = "history-del";
    borrar.title = "Eliminar conversación";
    borrar.setAttribute("aria-label", `Eliminar "${conv.titulo}"`);
    borrar.innerHTML = '<svg viewBox="0 0 24 24" class="trazo" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v5M14 11v5"/></svg>';
    borrar.addEventListener("click", () => {
      conversaciones = conversaciones.filter((c) => c.id !== conv.id);
      guardarConversaciones();
      if (actual && actual.id === conv.id) nuevaConversacion(), mostrarVista("historial");
      pintarHistorial();
    });

    li.append(abrir, borrar);
    el.history.appendChild(li);
  }
}

$("#btn-borrar-todo").addEventListener("click", () => {
  if (!confirm("¿Borrar todas las conversaciones guardadas?")) return;
  conversaciones = [];
  guardarConversaciones();
  if (!enviando) nuevaConversacion();
  mostrarVista("historial");
});
