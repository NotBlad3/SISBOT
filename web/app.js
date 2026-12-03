"use strict";

/* ================= Estado y almacenamiento ================= */
const CLAVE_CONVERSACIONES = "sisbot-conversaciones";
const CLAVE_NOMBRE = "sisbot-nombre";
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

let conversaciones = cargarConversaciones();
let actual = null;        // conversación abierta {id, titulo, fecha, turnos: []}
let enviando = false;

function cargarConversaciones() {
  try {
    const datos = JSON.parse(localStorage.getItem(CLAVE_CONVERSACIONES) || "[]");
    return Array.isArray(datos) ? datos : [];
  } catch {
    return [];
  }
}

function guardarConversaciones() {
  conversaciones = conversaciones.slice(0, MAX_CONVERSACIONES);
  try {
    localStorage.setItem(CLAVE_CONVERSACIONES, JSON.stringify(conversaciones));
  } catch {
    /* almacenamiento lleno o bloqueado: se sigue funcionando sin guardar */
  }
}

/* ================= Navegación ================= */
function mostrarVista(nombre) {
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${nombre}`));
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === nombre));
  if (nombre === "historial") pintarHistorial();
  if (nombre === "inicio") el.input.focus();
}

document.querySelectorAll(".nav-item").forEach((b) => {
  b.addEventListener("click", () => mostrarVista(b.dataset.view));
});

/* ================= Entrada y perfil ================= */
const entrada = $("#entrada");
const app = $("#app");
const menuPerfil = $("#menu-perfil");
const avatarBtn = $("#avatar-btn");
let sondeoEstado = null;

function nombreGuardado() {
  try { return localStorage.getItem(CLAVE_NOMBRE) || ""; } catch { return ""; }
}

function aplicarNombre(nombre) {
  try { localStorage.setItem(CLAVE_NOMBRE, nombre); } catch { /* sin almacenamiento */ }
  $("#saludo-nombre").textContent = nombre;
  $("#avatar-inicial").textContent = nombre.charAt(0).toUpperCase();
  $("#menu-nombre").textContent = nombre;
  $("#config-nombre").value = nombre;
}

function entrar(nombre) {
  aplicarNombre(nombre);
  entrada.classList.add("saliendo");
  setTimeout(() => { entrada.hidden = true; entrada.classList.remove("saliendo"); }, 450);
  app.hidden = false;
  app.classList.add("llegando");
  mostrarVista("inicio");
  revisarEstado();
  clearInterval(sondeoEstado);
  sondeoEstado = setInterval(revisarEstado, 30000);
}

function salir() {
  menuPerfil.hidden = true;
  avatarBtn.setAttribute("aria-expanded", "false");
  app.hidden = true;
  app.classList.remove("llegando");
  entrada.hidden = false;
  clearInterval(sondeoEstado);
  $("#nombre").value = nombreGuardado();
  $("#nombre").focus();
}

$("#form-entrada").addEventListener("submit", (e) => {
  e.preventDefault();
  const nombre = $("#nombre").value.trim();
  if (nombre) entrar(nombre);
});

$("#form-nombre").addEventListener("submit", (e) => {
  e.preventDefault();
  const nombre = $("#config-nombre").value.trim();
  if (nombre) aplicarNombre(nombre);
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
  mostrarVista("config");
  $("#config-nombre").focus();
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

$("#nombre").value = nombreGuardado();
$("#nombre").focus();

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

  if (turno.fuentes && turno.fuentes.length) {
    const det = document.createElement("details");
    det.className = "sources";
    const sum = document.createElement("summary");
    const motor = { api: "API de Claude", local: "modelo local", directa: "respuesta directa", busqueda: "fragmento sin redactar" }[turno.motor];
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
async function enviar(texto) {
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
      acumulado += ev.texto;
      if (!pintarPendiente) { pintarPendiente = true; requestAnimationFrame(pintarVivo); }
    } else if (ev.tipo === "estado" || ev.tipo === "reinicio") {
      if (ev.tipo === "reinicio") {
        acumulado = "";
        if (vivo) { vivo.msg.remove(); vivo = null; el.messages.appendChild(escribiendo); }
      }
      if (label && ev.texto) label.textContent = ev.texto;
    } else if (ev.tipo === "fin") {
      turno = { pregunta: texto, respuesta: ev.texto || "", fuentes: ev.fuentes || [], motor: ev.motor };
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
  conv.turnos.push(turno);
  conv.fecha = Date.now();
  conversaciones = [conv, ...conversaciones.filter((c) => c.id !== conv.id)];
  guardarConversaciones();

  // Si el usuario cambió de conversación mientras esperaba, no se pinta aquí.
  if (actual === conv) {
    pintarRespuesta(turno);
    bajar();
  }
  enviando = false;
  el.send.disabled = false;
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
    li.textContent = "Aún no tienes conversaciones. ¡Haz tu primera pregunta en Inicio!";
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
    borrar.textContent = "🗑";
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
