"use strict";
/* ================= Lo que aprende SISBOT (solo administrador) =================
   1. En las respuestas de la API del chat aparece "Guardar en SISBOT": el administrador revisa
      la pregunta y la respuesta y se guardan como pregunta frecuente (POST /api/admin/aprender).
   2. En "Subir archivos", el panel "Lo que aprendió SISBOT" muestra:
      - Respuestas de la API: guardadas solas en la memoria (sisbot/memoria.py). Se pueden borrar.
      - Aprobadas por ti: las guardadas con el botón. Se pueden editar y eliminar.
   Usa cuenta, markdown, guardarConversaciones y cerrarCuenta de app.js. */

(() => {
  const ventana = document.getElementById("ventana-aprender");
  const titulo = document.getElementById("aprender-titulo");
  const campoPregunta = document.getElementById("aprender-pregunta");
  const campoRespuesta = document.getElementById("aprender-respuesta");
  const textoFuentes = document.getElementById("aprender-fuentes");
  const estado = document.getElementById("aprender-estado");
  const guardar = document.getElementById("aprender-guardar");
  let edicion = null;   // {turno?, boton?, reemplaza?, fuentes}

  const nuevo = (tipo, clase, texto) => { const n = document.createElement(tipo); if (clase) n.className = clase; if (texto != null) n.textContent = texto; return n; };
  const ponerEstado = (texto, mal = false) => { estado.textContent = texto; estado.classList.toggle("mal", mal); };
  const fecha = (iso) => (iso ? new Date(iso).toLocaleDateString("es-PE", { day: "numeric", month: "short", year: "numeric" }) : "");
  const veces = (n) => `${n} ${n === 1 ? "vez" : "veces"}`;

  async function pedirJson(ruta, datos) {
    let r;
    try {
      r = await fetch(ruta, datos === undefined ? { cache: "no-store" }
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
    } catch { throw new Error("No se pudo conectar con el servidor."); }
    const json = await r.json().catch(() => ({}));
    if (r.status === 401 && typeof cerrarCuenta === "function") { cerrarCuenta(json.error); throw new Error(json.error); }
    if (!r.ok) throw new Error(json.error || `Error del servidor (${r.status}).`);
    return json;
  }

  /* ---------- Botón en el chat ---------- */
  window.botonAprender = (contenedor, turno) => {
    if (cuenta?.rol !== "admin" || turno.error || !["api", "guardada"].includes(turno.motor)) return;
    if (!turno.respuesta?.trim()) return;
    const b = nuevo("button", "aprender");
    b.type = "button";
    b.innerHTML = '<svg viewBox="0 0 24 24" class="trazo" aria-hidden="true"><path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/></svg><span>Guardar en SISBOT</span>';
    if (turno.aprendida) marcarHecho(b);
    b.addEventListener("click", () => abrir({
      turno, boton: b, pregunta: turno.pregunta, respuesta: turno.respuesta,
      fuentes: (turno.fuentes || []).map((f) => ({ chunk_id: f.chunk_id, title: f.title, source: f.source })),
    }));
    contenedor.appendChild(b);
  };

  function marcarHecho(b) {
    b.classList.add("hecho");
    b.querySelector("span").textContent = "Guardada en SISBOT ✓";
  }

  /* ---------- Ventana para guardar o editar ---------- */
  function abrir(datos) {
    edicion = datos;
    titulo.textContent = datos.reemplaza ? "Editar respuesta aprobada" : "Guardar en SISBOT";
    guardar.textContent = datos.reemplaza ? "Guardar cambios" : "Guardar en SISBOT";
    campoPregunta.value = datos.pregunta || "";
    campoRespuesta.value = datos.respuesta || "";
    const nombres = datos.fuentes.map((f) => f.title || f.source).filter(Boolean);
    textoFuentes.textContent = nombres.length ? `Fuentes que se citarán: ${nombres.join("; ")}.` : "Esta respuesta no tiene fuentes citadas: revísala con cuidado.";
    ponerEstado("");
    guardar.disabled = false;
    ventana.showModal();
    campoPregunta.focus();
  }

  document.getElementById("aprender-cancelar").addEventListener("click", () => ventana.close());
  ventana.addEventListener("keydown", (e) => { if (e.key === "Escape") e.stopPropagation(); });

  document.getElementById("form-aprender").addEventListener("submit", async (e) => {
    e.preventDefault();
    guardar.disabled = true;
    ponerEstado("Guardando…");
    try {
      const datos = await pedirJson("/api/admin/aprender", {
        pregunta: campoPregunta.value, respuesta: campoRespuesta.value,
        fuentes: edicion.fuentes, reemplaza: edicion.reemplaza || null,
      });
      if (edicion.turno) {
        edicion.turno.aprendida = true;
        if (typeof guardarConversaciones === "function") guardarConversaciones();
      }
      if (edicion.boton) marcarHecho(edicion.boton);
      pintar(datos);
      ponerEstado(edicion.reemplaza ? "Cambios guardados." : datos.reemplazada ? "Actualizada: reemplazó a la que ya existía." : "Guardada. SISBOT ya la usa.");
      setTimeout(() => ventana.close(), 900);
    } catch (error) {
      guardar.disabled = false;
      ponerEstado(error.message, true);
    }
  });

  /* ---------- Panel "Lo que aprendió SISBOT" ---------- */
  const lista = document.getElementById("aprendido");
  const resumen = document.getElementById("resumen-aprendido");
  const nota = document.getElementById("nota-aprendido");
  const aviso = document.getElementById("aviso-aprendido");
  const botonGuardadas = document.getElementById("ver-guardadas");
  const botonAprobadas = document.getElementById("ver-aprobadas");
  let datosPanel = { guardadas: [], aprobadas: [], resumen: { guardadas: 0, ahorradas: 0 }, dias: 0 };
  let pestania = "guardadas";

  const avisar = (texto, mal = false) => { aviso.textContent = texto; aviso.hidden = !texto; aviso.classList.toggle("mal", mal); };

  window.cargarAprendido = async () => {
    try { pintar(await pedirJson("/api/admin/aprendido")); avisar(""); }
    catch (e) { resumen.textContent = e.message; }
  };

  function pintar(datos) {
    if (datos.guardadas) datosPanel = datos;
    const { resumen: r, guardadas, aprobadas, dias } = datosPanel;
    resumen.textContent = dias
      ? `${r.guardadas} ${r.guardadas === 1 ? "respuesta guardada" : "respuestas guardadas"} de la API · ` +
        `${r.ahorradas} ${r.ahorradas === 1 ? "consulta ahorrada" : "consultas ahorradas"} a la API · ` +
        `${aprobadas.length} ${aprobadas.length === 1 ? "aprobada" : "aprobadas"} por ti.`
      : `La memoria de la API está apagada (MEMORIA_API_DIAS=0) · ${aprobadas.length} aprobadas por ti.`;
    botonGuardadas.querySelector("b").textContent = guardadas.length;
    botonAprobadas.querySelector("b").textContent = aprobadas.length;
    botonGuardadas.setAttribute("aria-pressed", pestania === "guardadas");
    botonAprobadas.setAttribute("aria-pressed", pestania === "aprobadas");
    nota.textContent = pestania === "guardadas"
      ? `Se guardan solas cuando la API responde. Duran ${dias} días y se borran al cambiar los documentos. Borra las que estén mal.`
      : "Las guardaste con el botón \"Guardar en SISBOT\" del chat. Son permanentes: el modelo local las responde sin usar la API.";
    const filas = pestania === "guardadas" ? guardadas.map(filaGuardada) : aprobadas.map(filaAprobada);
    if (!filas.length) filas.push(nuevo("li", "vacio", pestania === "guardadas"
      ? "Todavía no hay respuestas guardadas. Aparecen cuando la API responde una pregunta."
      : "Todavía no apruebas ninguna. Usa \"Guardar en SISBOT\" en una respuesta de la API del chat."));
    lista.replaceChildren(...filas);
  }

  function verRespuesta(texto) {
    const det = nuevo("details", "aprendida-respuesta");
    det.append(nuevo("summary", "", "Ver respuesta"));
    const cuerpo = nuevo("div", "cuerpo");
    cuerpo.innerHTML = typeof markdown === "function" ? markdown(texto) : "";
    if (!cuerpo.innerHTML) cuerpo.textContent = texto;
    det.append(cuerpo);
    return det;
  }

  function botonera(...botones) {
    const caja = nuevo("div", "doc-botones");
    for (const [texto, accion, clase] of botones) {
      const b = nuevo("button", clase || "", texto);
      b.type = "button";
      b.addEventListener("click", () => accion(b));
      caja.append(b);
    }
    return caja;
  }

  function filaGuardada(g) {
    const li = nuevo("li", "doc");
    const info = nuevo("div");
    const detalle = nuevo("small");
    detalle.append(nuevo("span", "usos", `Reutilizada ${veces(g.usos)}`), ` · guardada el ${fecha(g.creada)} · vence el ${fecha(g.vence)}`);
    if (g.fuentes.length) detalle.append(` · ${g.fuentes.join("; ")}`);
    info.append(nuevo("strong", "", g.pregunta), detalle);
    li.append(info, botonera(["Borrar", (b) => {
      if (!confirm(`¿Borrar la respuesta guardada de "${g.pregunta}"? La próxima vez que alguien lo pregunte, responderá la API de nuevo.`)) return;
      accion(b, { accion: "borrar_guardada", clave: g.clave }, "Respuesta borrada.");
    }, "peligro"]), verRespuesta(g.texto));
    return li;
  }

  function filaAprobada(a) {
    const li = nuevo("li", "doc");
    const info = nuevo("div");
    const detalle = nuevo("small", "", `Aprobada el ${fecha(a.fecha)}`);
    if (a.fuentes.length) detalle.append(` · ${a.fuentes.join("; ")}`);
    info.append(nuevo("strong", "", a.pregunta), detalle);
    li.append(info, botonera(
      ["Editar", () => abrir({
        reemplaza: a.id, pregunta: a.pregunta, respuesta: a.respuesta,
        fuentes: [...a.fuentes.map((t) => ({ title: t })), ...a.derivado_de.map((c) => ({ chunk_id: c }))],
      })],
      ["Eliminar", (b) => {
        if (!confirm(`¿Eliminar "${a.pregunta}"? SISBOT dejará de usar esta respuesta.`)) return;
        accion(b, { accion: "borrar_aprobada", id: a.id }, "Respuesta aprobada eliminada.");
      }, "peligro"],
    ), verRespuesta(a.respuesta));
    return li;
  }

  async function accion(boton, datos, mensaje) {
    boton.disabled = true;
    try { pintar(await pedirJson("/api/admin/aprendido", datos)); avisar(mensaje); }
    catch (e) { boton.disabled = false; avisar(e.message, true); }
  }

  botonGuardadas.addEventListener("click", () => { pestania = "guardadas"; pintar({}); });
  botonAprobadas.addEventListener("click", () => { pestania = "aprobadas"; pintar({}); });
  document.getElementById("actualizar-aprendido").addEventListener("click", () => window.cargarAprendido());
})();
