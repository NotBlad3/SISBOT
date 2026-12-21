"use strict";
/* ================= Voz: micrófono (Whisper en el servidor) y lectura en voz alta =================
   1. El botón 🎤 graba con MediaRecorder; la grabación termina sola tras un silencio
      (o al tocar el botón otra vez; Esc la cancela).
   2. El audio va a POST /api/voz, donde Whisper lo convierte en texto (sin API).
   3. El texto se envía como una pregunta normal (enviar() de app.js).
   4. Si la pregunta se dictó, SISBOT lee la respuesta en voz alta (speechSynthesis del
      navegador, si tiene una voz en español). Cada respuesta tiene además un botón "Escuchar".
   La consola del navegador muestra cuánto tardó cada paso: [voz] Hablaste ... */

(() => {
  const btn = document.getElementById("btn-mic");
  const input = document.getElementById("input");
  const placeholder = input.placeholder;

  const SILENCIO_FIN_MS = 1300;   // silencio que cierra la grabación después de hablar
  const SIN_VOZ_MS = 8000;        // si no hablas en este tiempo, se cancela
  const MAX_GRABACION_MS = 30000;

  let estado = "libre";           // libre | grabando | transcribiendo
  let grabador = null, flujo = null, audioCtx = null, rafId = 0, cancelado = false, inicio = 0;

  const puedeGrabar = !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && window.isSecureContext);

  function ponerEstado(nuevo, texto = placeholder) {
    estado = nuevo;
    btn.classList.toggle("grabando", nuevo === "grabando");
    btn.classList.toggle("pensando", nuevo === "transcribiendo");
    btn.setAttribute("aria-label", nuevo === "grabando" ? "Terminar de hablar" : "Hablar");
    btn.title = btn.getAttribute("aria-label");
    input.placeholder = texto;
  }

  function avisar(texto) {
    ponerEstado("libre", texto);
    setTimeout(() => { if (estado === "libre") input.placeholder = placeholder; }, 3500);
  }

  function soltarMicrofono() {
    cancelAnimationFrame(rafId);
    flujo?.getTracks().forEach((t) => t.stop());
    audioCtx?.close().catch(() => {});
    flujo = audioCtx = null;
  }

  // Detecta cuándo empiezas a hablar y cuándo te callas, midiendo el volumen.
  function vigilarSilencio() {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const analizador = audioCtx.createAnalyser();
    analizador.fftSize = 1024;
    audioCtx.createMediaStreamSource(flujo).connect(analizador);
    const muestras = new Float32Array(analizador.fftSize);
    let ruido = 0, medidas = 0, hablo = false, ultimoSonido = performance.now();

    const paso = () => {
      analizador.getFloatTimeDomainData(muestras);
      let suma = 0;
      for (const m of muestras) suma += m * m;
      const volumen = Math.sqrt(suma / muestras.length);
      const ahora = performance.now();
      if (ahora - inicio < 350) { ruido += volumen; medidas++; }            // ruido de fondo
      const umbral = Math.max(0.015, (medidas ? ruido / medidas : 0) * 2.5);
      if (volumen > umbral) { hablo = true; ultimoSonido = ahora; }
      btn.style.setProperty("--nivel", Math.min(1, volumen * 12).toFixed(2));

      if ((hablo && ahora - ultimoSonido > SILENCIO_FIN_MS) || ahora - inicio > MAX_GRABACION_MS) return terminar();
      if (!hablo && ahora - inicio > SIN_VOZ_MS) { cancelado = true; terminar(); return avisar("No escuché nada. Toca el micrófono e inténtalo de nuevo."); }
      rafId = requestAnimationFrame(paso);
    };
    rafId = requestAnimationFrame(paso);
  }

  async function empezar() {
    if (typeof enviando !== "undefined" && enviando) return;
    window.detenerLectura?.();
    try {
      flujo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch (e) {
      soltarMicrofono();
      return avisar(e.name === "NotAllowedError"
        ? "Permite el micrófono en el navegador (icono junto a la dirección)."
        : "No se encontró un micrófono.");
    }
    const tipo = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]
      .find((t) => MediaRecorder.isTypeSupported(t)) || "";
    grabador = new MediaRecorder(flujo, tipo ? { mimeType: tipo } : undefined);
    const trozos = [];
    cancelado = false;
    grabador.ondataavailable = (e) => { if (e.data.size) trozos.push(e.data); };
    grabador.onstop = () => {
      const duracion = (performance.now() - inicio) / 1000;
      soltarMicrofono();
      if (cancelado) { if (estado !== "libre") ponerEstado("libre"); return; }
      transcribir(new Blob(trozos, { type: grabador.mimeType || "audio/webm" }), duracion);
    };
    inicio = performance.now();
    grabador.start();
    ponerEstado("grabando", "Escuchando… (toca el micrófono para terminar)");
    vigilarSilencio();
  }

  function terminar() {
    cancelAnimationFrame(rafId);
    if (grabador?.state === "recording") grabador.stop();
  }

  async function transcribir(audio, grabacion) {
    ponerEstado("transcribiendo", "Transcribiendo…");
    let datos = {}, r;
    try {
      r = await fetch("/api/voz", { method: "POST", headers: { "Content-Type": audio.type.split(";")[0] }, body: audio });
      datos = await r.json().catch(() => ({}));
    } catch {
      return avisar("No se pudo conectar con el servidor.");
    }
    if (r.status === 401 && typeof cerrarCuenta === "function") { ponerEstado("libre"); return cerrarCuenta(datos.error); }
    if (!r.ok) return avisar(datos.error || `Error del servidor (${r.status}).`);
    const texto = (datos.texto || "").trim();
    if (!texto) return avisar("No te entendí bien. Inténtalo otra vez, un poco más cerca del micrófono.");
    ponerEstado("libre");
    enviar(texto, { voz: { grabacion, transcripcion: datos.segundos || 0 } });   // app.js
  }

  btn.addEventListener("click", () => {
    if (estado === "libre") empezar();
    else if (estado === "grabando") terminar();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && estado === "grabando") { cancelado = true; terminar(); }
  });

  // Solo se muestra si el navegador puede grabar y el servidor tiene la voz encendida.
  if (puedeGrabar) {
    fetch("/api/salud").then((r) => r.json()).then((s) => { btn.hidden = !s.voz; }).catch(() => {});
  }

  /* ---------- Lectura en voz alta ----------
     Principal: la voz propia de SISBOT (Piper en el servidor, POST /api/hablar).
     Respaldo: las voces del navegador/Windows (speechSynthesis), si el servidor no tiene Piper. */
  const CLAVE_LECTOR = "sisbot-lector";
  let preferencias = { voz: null, velocidad: 1 };
  try { Object.assign(preferencias, JSON.parse(localStorage.getItem(CLAVE_LECTOR) || "{}")); } catch { /* sin guardar */ }
  const guardarPreferencias = () => { try { localStorage.setItem(CLAVE_LECTOR, JSON.stringify(preferencias)); } catch { /* */ } };

  let vocesServidor = [];      // [{id, nombre}] ; vacío = usar el navegador
  let turnoLectura = 0;        // cada lectura nueva cancela la anterior
  let audioActual = null;

  // Quita el formato (markdown, citas [1], tablas) para que se lea natural.
  function textoPlano(md) {
    return md
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/^\|?[\s:-]+\|[\s|:-]*$/gm, " ")
      .replace(/\|/g, ", ")
      .replace(/\[(\d+(?:\s*,\s*\d+)*)\]/g, "")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/[*_#>`~]/g, "")
      .replace(/^\s*[-•]\s+/gm, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  // Partes cortas: la primera frase sola (para empezar a hablar rápido), luego grupos de ~250 caracteres.
  function partes(md) {
    const frases = textoPlano(md).match(/[^.!?]+[.!?]*/g)?.map((f) => f.trim()).filter(Boolean) || [];
    const grupos = [];
    for (const f of frases) {
      const ultimo = grupos[grupos.length - 1];
      if (grupos.length > 1 && ultimo.length + f.length < 250) grupos[grupos.length - 1] = `${ultimo} ${f}`;
      else grupos.push(f.slice(0, 650));
    }
    return grupos;
  }

  async function pedirAudio(texto) {
    const r = await fetch("/api/hablar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texto, voz: preferencias.voz, velocidad: preferencias.velocidad }),
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `Error ${r.status}`);
    return URL.createObjectURL(await r.blob());
  }

  function reproducir(url, turno) {
    return new Promise((listo) => {
      if (turno !== turnoLectura) return listo();
      const audio = audioActual = new Audio(url);
      const fin = () => { URL.revokeObjectURL(url); listo(); };
      audio.onended = audio.onerror = audio.onpause = fin;
      audio.play().catch(fin);
    });
  }

  async function leerConServidor(md, turno) {
    const lista = partes(md);
    if (!lista.length) return;
    let siguiente = pedirAudio(lista[0]);
    for (let i = 0; i < lista.length; i++) {
      let url;
      try { url = await siguiente; } catch (e) { console.warn("[lector]", e.message); return; }
      if (turno !== turnoLectura) { URL.revokeObjectURL(url); return; }
      if (i + 1 < lista.length) siguiente = pedirAudio(lista[i + 1]);   // prepara la siguiente mientras suena esta
      await reproducir(url, turno);
    }
  }

  // Respaldo con las voces del navegador.
  const sintesis = window.speechSynthesis;
  function leerConNavegador(md, turno) {
    return new Promise((listo) => {
      if (!sintesis) return listo();
      const voces = sintesis.getVoices();
      const voz = voces.find((v) => /^es(-|_)(PE|419|MX|US)/i.test(v.lang)) || voces.find((v) => /^es/i.test(v.lang));
      const frases = textoPlano(md).match(/[^.!?]+[.!?]*/g) || [];
      if (!frases.length) return listo();
      frases.forEach((f, i) => {
        const u = new SpeechSynthesisUtterance(f.trim());
        u.lang = voz?.lang || "es-PE";
        if (voz) u.voice = voz;
        u.rate = preferencias.velocidad;
        if (i === frases.length - 1) u.onend = u.onerror = listo;
        sintesis.speak(u);
      });
      const vigilar = setInterval(() => { if (turno !== turnoLectura) { clearInterval(vigilar); listo(); } }, 200);
    });
  }

  function detenerLectura() {
    turnoLectura++;
    if (audioActual) { audioActual.pause(); audioActual = null; }
    sintesis?.cancel();
    document.querySelectorAll(".escuchar.hablando").forEach(marcarBoton);
  }
  function marcarBoton(b, hablando = false) {
    b.classList.toggle("hablando", hablando);
    b.querySelector("span").textContent = hablando ? "Detener" : "Escuchar";
  }

  // Lee una respuesta; devuelve una promesa que termina al acabar (o al cancelar).
  window.leerEnVoz = (md) => {
    detenerLectura();
    const turno = turnoLectura;
    return vocesServidor.length ? leerConServidor(md, turno) : leerConNavegador(md, turno);
  };
  window.detenerLectura = detenerLectura;

  window.botonEscuchar = (burbuja, md) => {
    if (!md.trim() || (!vocesServidor.length && !sintesis)) return;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "escuchar";
    b.innerHTML = '<svg viewBox="0 0 24 24" class="trazo" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/></svg><span>Escuchar</span>';
    b.addEventListener("click", () => {
      if (b.classList.contains("hablando")) return detenerLectura();
      leerEnVoz(md).finally(() => marcarBoton(b));
      marcarBoton(b, true);
    });
    burbuja.appendChild(b);
  };

  /* ---------- Ajustes: elegir voz y velocidad ---------- */
  const fila = document.getElementById("config-voz-fila");
  const selector = document.getElementById("config-voz");
  const velocidad = document.getElementById("config-velocidad");
  const velocidadValor = document.getElementById("config-velocidad-valor");
  const probar = document.getElementById("btn-probar-voz");

  const pintarVelocidad = () => { velocidadValor.textContent = `${Number(preferencias.velocidad).toFixed(1)}×`; };
  velocidad.value = preferencias.velocidad;
  pintarVelocidad();

  fetch("/api/voces").then((r) => r.json()).then((d) => {
    vocesServidor = d.voces || [];
    if (!vocesServidor.length) return;
    if (!vocesServidor.some((v) => v.id === preferencias.voz)) preferencias.voz = d.por_defecto;
    selector.innerHTML = "";
    for (const v of vocesServidor) selector.add(new Option(v.nombre, v.id, false, v.id === preferencias.voz));
    fila.hidden = false;
  }).catch(() => {});

  selector.addEventListener("change", () => { preferencias.voz = selector.value; guardarPreferencias(); probar.click(); });
  velocidad.addEventListener("input", () => { preferencias.velocidad = Number(velocidad.value); pintarVelocidad(); guardarPreferencias(); });
  probar.addEventListener("click", async () => {
    probar.disabled = true;
    probar.textContent = "Cargando…";
    const nombre = cuenta?.nombre ? `, ${cuenta.nombre.split(" ")[0]}` : "";
    const reproducirPrueba = leerEnVoz(`Hola${nombre}. Soy SISBOT, el asistente de la Escuela de Ingeniería de Sistemas e Informática. Así sonará mi voz.`);
    setTimeout(() => { probar.textContent = "Probar"; probar.disabled = false; }, 600);
    await reproducirPrueba;
  });
})();
