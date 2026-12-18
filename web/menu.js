"use strict";
/* Login, menú en carrusel, efecto de inmersión y visor 3D.
   Usa $, mostrarVista y las demás funciones de app.js (se carga después). */

const cuerpo = document.body;
const pantallas = { entrada: $("#entrada"), menu: $("#menu"), app: $("#app") };
const SECCIONES = {
  inicio: { nombre: "SISBOT", logo: "sisbot" },
  epis3d: { nombre: "EPISI 3D", logo: "episi3d" },
  registro: { nombre: "Historial y ajustes", logo: "ajustes" },
  archivos: { nombre: "Subir archivos", logo: "archivos" },
  estadisticas: { nombre: "Estadísticas", logo: "estadisticas" },
};
const sinMovimiento = matchMedia("(prefers-reduced-motion: reduce)");
const limitar = (v, a, b) => Math.min(b, Math.max(a, v));

function activar(nombre) {
  for (const [k, p] of Object.entries(pantallas)) p.classList.toggle("activa", k === nombre);
}

/* ================= Fondo: estrellas, o tuercas y llaves para el administrador =================
   Los dos se aceleran durante el viaje entre pantallas. */
const HERRAMIENTAS = (() => {
  const tuerca = new Path2D();       // hexágono con agujero
  for (let i = 0; i < 6; i++) tuerca.lineTo(Math.cos((i * Math.PI) / 3), Math.sin((i * Math.PI) / 3));
  tuerca.closePath(); tuerca.moveTo(0.5, 0); tuerca.arc(0, 0, 0.5, 0, Math.PI * 2);
  const engranaje = new Path2D();
  for (let i = 0; i < 40; i++) {
    const a = (i / 40) * Math.PI * 2, r = i % 5 < 2 ? 1 : 0.78;
    engranaje.lineTo(Math.cos(a) * r, Math.sin(a) * r);
  }
  engranaje.closePath(); engranaje.moveTo(0.36, 0); engranaje.arc(0, 0, 0.36, 0, Math.PI * 2);
  // Llave inglesa: boca abierta arriba, mango y ojo abajo
  const llave = new Path2D("M-.16-.62 -.16-1.02A.46.46 0 0 0-.2-.2L-.15.62A.34.34 0 1 0 .15.62L.2-.2A.46.46 0 0 0 .16-1.02L.16-.62 0-.52ZM.15.92A.15.15 0 1 1-.15.92 .15.15 0 1 1 .15.92Z");
  return [tuerca, llave, engranaje, llave];
})();

const estrellas = (() => {
  const lienzo = $("#estrellas"), g = lienzo.getContext("2d");
  let w = 0, h = 0, cuadro = 0, activo = false, vel = 1, meta = 1, antes = 0, taller = false;
  const lista = Array.from({ length: 190 }, () => ({ x: Math.random() * 2 - 1, y: Math.random() * 2 - 1, z: Math.random() * 0.95 + 0.05 }));
  // Más separadas y cerca de los bordes: el centro queda libre para leer
  const lejos = () => { const a = Math.random() * Math.PI * 2, d = 0.35 + Math.random() * 0.65; return { x: Math.cos(a) * d, y: Math.sin(a) * d }; };
  const piezas = Array.from({ length: 34 }, (_, i) => ({ ...lejos(), z: (i + 1) / 34, forma: HERRAMIENTAS[i % 4], giro: Math.random() * 6.3, rot: (Math.random() < 0.5 ? -1 : 1) * (0.15 + Math.random() * 0.35) }));

  function pintarPiezas(dt) {
    const e = Math.min(devicePixelRatio, 1.5), esc = Math.max(w, h) * 0.5;
    for (const p of piezas) {
      p.z -= dt * 0.026 * vel;
      p.giro += dt * p.rot * Math.min(6, vel);
      if (p.z <= 0.08) { Object.assign(p, lejos()); p.z = 1; }
      const x = w / 2 + (p.x / p.z) * esc * 0.5, y = h / 2 + (p.y / p.z) * esc * 0.5, t = Math.min(90, 11 / p.z);
      if (x < -t || x > w + t || y < -t || y > h + t) { if (dt) { Object.assign(p, lejos()); p.z = 1; } continue; }
      const c = Math.cos(p.giro) * t * e, s = Math.sin(p.giro) * t * e;
      g.setTransform(c, s, -s, c, x * e, y * e);
      const lado = Math.min(1, Math.abs(x - w / 2) / (w * 0.4));      // casi transparentes detrás del texto
      g.globalAlpha = Math.min(1, (1 - p.z) * 2.2) * (0.1 + 0.4 * lado * lado);
      g.fillStyle = "#9fb0c9";
      g.fill(p.forma, "evenodd");
      g.globalAlpha *= 1.5; g.lineWidth = 1.2 / t; g.strokeStyle = "#e3ecfb";
      g.stroke(p.forma);
    }
    g.setTransform(e, 0, 0, e, 0, 0);
    g.globalAlpha = 1;
  }

  function medir() {
    const e = Math.min(devicePixelRatio, 1.5);
    w = innerWidth; h = innerHeight;
    lienzo.width = w * e; lienzo.height = h * e;
    g.setTransform(e, 0, 0, e, 0, 0);
    if (!activo) pintar(0);
  }
  function pintar(dt) {
    g.clearRect(0, 0, w, h);
    if (taller) { pintarPiezas(dt); return; }
    g.lineCap = "round"; g.strokeStyle = "#cfe0ff";
    const esc = Math.max(w, h) * 0.5;
    for (const s of lista) {
      const z0 = s.z;
      s.z -= dt * 0.022 * vel;
      if (s.z <= 0.03) { s.z = 1; s.x = Math.random() * 2 - 1; s.y = Math.random() * 2 - 1; continue; }
      const x = w / 2 + (s.x / s.z) * esc * 0.5, y = h / 2 + (s.y / s.z) * esc * 0.5;
      if (x < -60 || x > w + 60 || y < -60 || y > h + 60) { if (dt) s.z = 0.02; continue; }
      const cola = Math.min(1, z0 + 0.002 + (vel - 1) * 0.0011);
      g.globalAlpha = (1 - s.z) * 0.75;
      g.lineWidth = (1 - s.z) * 1.9 + 0.3;
      g.beginPath();
      g.moveTo(w / 2 + (s.x / cola) * esc * 0.5, h / 2 + (s.y / cola) * esc * 0.5);
      g.lineTo(x, y); g.stroke();
    }
    g.globalAlpha = 1;
  }
  function paso(t) {
    const dt = Math.min(0.05, (t - antes) / 1000 || 0); antes = t;
    vel += (meta - vel) * Math.min(1, dt * 7);
    pintar(dt);
    cuadro = activo ? requestAnimationFrame(paso) : 0;
  }
  addEventListener("resize", medir);
  medir();
  return {
    // Solo se animan en el login y el menú: dentro de las secciones la GPU queda libre para Ollama.
    encender(si) {
      activo = si && !sinMovimiento.matches && !document.hidden;
      if (activo && !cuadro) { antes = performance.now(); cuadro = requestAnimationFrame(paso); }
    },
    velocidad(v) { meta = v; },
    modoTaller(si) { taller = si; if (!activo) pintar(0); },
  };
})();
const refrescarEstrellas = () => estrellas.encender(["entrada", "menu"].includes(cuerpo.dataset.pantalla));
document.addEventListener("visibilitychange", refrescarEstrellas);

/* ================= Inmersión ================= */
let viajando = false;
const animar = (nodo, cuadros, opciones) => nodo.animate(cuadros, { fill: "both", ...opciones });

function apuntar(nodo) {
  const r = nodo.getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  cuerpo.style.setProperty("--fx", `${x}px`); cuerpo.style.setProperty("--fy", `${y}px`);
  return { origen: `${x}px ${y}px` };
}

/** Viaja de una pantalla a otra. `dentro`: avanza hacia `foco`; si no, retrocede y sale por él. */
async function viajar({ desde, hacia, foco, dentro = true, alCruzar }) {
  if (viajando) return false;
  viajando = true;
  cuerpo.classList.add("viajando");
  const a = pantallas[desde], b = pantallas[hacia], destello = $("#destello");

  if (sinMovimiento.matches) {
    alCruzar?.(); activar(hacia);
    await animar(b, [{ opacity: 0 }, { opacity: 1 }], { duration: 180 }).finished;
  } else {
    const { origen } = apuntar(foco);
    const anims = [];
    estrellas.encender(true);
    estrellas.velocidad(dentro ? 42 : 14);
    const ida = dentro ? 820 : 420, vuelta = dentro ? 760 : 820;
    a.style.transformOrigin = dentro ? origen : "50% 50%";
    anims.push(animar(a, dentro
      ? [{ transform: "scale(1)", opacity: 1 }, { opacity: 1, offset: 0.72 }, { transform: "scale(7.5)", opacity: 0 }]
      : [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(.72)", opacity: 0 }],
      { duration: ida, easing: dentro ? "cubic-bezier(.7,0,.75,.35)" : "cubic-bezier(.5,0,.8,.5)" }));
    if (dentro) anims.push(animar(destello, [{ opacity: 0 }, { opacity: 0, offset: 0.42 }, { opacity: 1 }], { duration: ida, easing: "ease-in" }));
    await anims[0].finished;

    alCruzar?.(); activar(hacia);
    estrellas.velocidad(1);
    b.style.transformOrigin = dentro ? "50% 50%" : origen;
    const llegada = animar(b, dentro
      ? [{ transform: "scale(.8)", opacity: 0 }, { opacity: 1, offset: 0.5 }, { transform: "scale(1)", opacity: 1 }]
      : [{ transform: "scale(4.2)", opacity: 0 }, { opacity: 1, offset: 0.55 }, { transform: "scale(1)", opacity: 1 }],
      { duration: vuelta, easing: "cubic-bezier(.16,.84,.28,1)" });
    anims.push(llegada);
    if (dentro) anims.push(animar(destello, [{ opacity: 1 }, { opacity: 0 }], { duration: 620, easing: "ease-out" }));
    await llegada.finished;
    anims.forEach((x) => x.cancel());
    a.style.transformOrigin = b.style.transformOrigin = "";
  }
  viajando = false;
  cuerpo.classList.remove("viajando");
  refrescarEstrellas();
  return true;
}

function ponerBarra(pantalla) {
  cuerpo.dataset.pantalla = pantalla;
  const s = SECCIONES[pantalla] || SECCIONES.inicio;
  $("#barra-logo").src = `img/logo-${s.logo}.svg`;
  $("#barra-nombre").textContent = s.nombre;
}

/* ================= Carrusel ================= */
const todasLasCartas = [...document.querySelectorAll(".carta")];
let cartas = todasLasCartas.filter((c) => !c.classList.contains("solo-admin"));
let indice = 0;

/** Muestra u oculta lo que es solo del administrador. El permiso real lo revisa el servidor. */
function ponerRol(rol) {
  const admin = rol === "admin";
  cuerpo.dataset.rol = admin ? "admin" : "estudiante";
  cartas = todasLasCartas.filter((c) => admin || !c.classList.contains("solo-admin"));
  estrellas.modoTaller(admin);
  girarA(0);
}

function girarA(i) {
  indice = (i + cartas.length) % cartas.length;
  cartas.forEach((c, k) => {
    const d = (k - indice + cartas.length) % cartas.length;
    c.dataset.pos = d === 0 ? "0" : d === 1 ? "1" : d === cartas.length - 1 ? "-1" : "2";
    c.tabIndex = d === 0 ? 0 : -1;
    c.classList.remove("siguiendo");
    c.style.removeProperty("--rx"); c.style.removeProperty("--ry");
  });
  document.querySelectorAll("#puntos button").forEach((p, k) => p.setAttribute("aria-current", String(k === indice)));
  cuerpo.dataset.acento = cartas[indice].dataset.logo;
}
$("#flecha-izq").addEventListener("click", () => girarA(indice - 1));
$("#flecha-der").addEventListener("click", () => girarA(indice + 1));
document.querySelectorAll("#puntos button").forEach((p) => p.addEventListener("click", () => girarA(+p.dataset.ir)));

let arrastre = null, huboArrastre = false;
$("#carrusel").addEventListener("pointerdown", (e) => { arrastre = e.clientX; huboArrastre = false; });
addEventListener("pointerup", (e) => {
  if (arrastre === null) return;
  const d = e.clientX - arrastre; arrastre = null;
  if (cuerpo.dataset.pantalla === "menu" && Math.abs(d) > 45) { huboArrastre = true; girarA(indice + (d < 0 ? 1 : -1)); }
});
addEventListener("pointercancel", () => { arrastre = null; });

todasLasCartas.forEach((c) => c.addEventListener("click", () => {
  const k = cartas.indexOf(c);
  if (huboArrastre) { huboArrastre = false; return; }
  if (k === indice) entrarASeccion(c.dataset.seccion); else girarA(k);
}));

addEventListener("keydown", (e) => {
  if (viajando || e.target.matches("input, textarea")) return;
  if (cuerpo.dataset.pantalla === "menu") {
    if (e.key === "ArrowLeft") girarA(indice - 1);
    else if (e.key === "ArrowRight") girarA(indice + 1);
    else if (e.key === "Enter" && e.target === cuerpo) entrarASeccion(cartas[indice].dataset.seccion);
  } else if (e.key === "Escape" && cuerpo.dataset.pantalla !== "entrada") volverAlMenu();
});

/* Inclinación que sigue al cursor, en el login y en la carta del centro */
function inclinable(nodo, grados, vale = () => true) {
  nodo.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch" || viajando || sinMovimiento.matches || !vale()) return;
    const r = nodo.getBoundingClientRect();
    const x = limitar((e.clientX - r.left) / r.width, 0, 1), y = limitar((e.clientY - r.top) / r.height, 0, 1);
    nodo.classList.add("siguiendo");
    nodo.style.setProperty("--ry", `${(x - 0.5) * 2 * grados}deg`); nodo.style.setProperty("--rx", `${(0.5 - y) * 2 * grados}deg`);
    nodo.style.setProperty("--mx", `${x * 100}%`); nodo.style.setProperty("--my", `${y * 100}%`);
  });
  nodo.addEventListener("pointerleave", () => {
    nodo.classList.remove("siguiendo");
    nodo.style.setProperty("--rx", "0deg"); nodo.style.setProperty("--ry", "0deg");
  });
}
inclinable($("#pase"), 9);

/* ================= Giro del pase: estudiante ⇄ administrador =================
   La tarjeta se queda en su sitio y gira sobre su eje (como una lata): se aleja hacia el
   fondo mientras gira, un reflejo la recorre, las estrellas aceleran y el fondo nuevo
   entra con un leve empuje de cámara. El cambio de modo ocurre a mitad del giro (de canto). */
let girandoPase = false;
function girarPase(cambiar) {
  if (girandoPase) return;
  if (sinMovimiento.matches) { cambiar(); return; }
  girandoPase = true;
  const pase = $("#pase"), brillo = pase.querySelector(".giro-brillo");
  const lado = cuerpo.dataset.rol === "admin" ? 1 : -1;        // hacia admin gira a un lado, al volver al otro
  const MITAD = 250;                                           // 0.5 s en total
  pase.classList.remove("siguiendo");
  pase.style.setProperty("--rx", "0deg"); pase.style.setProperty("--ry", "0deg");
  const lejos = (g) => `translateY(-14px) translateZ(-320px) rotateX(10deg) rotateY(${g}deg) scale(.96)`;

  estrellas.velocidad(9);
  brillo?.animate([{ transform: `translateX(${-lado * 50}%)`, opacity: 0 }, { opacity: 1, offset: .5 }, { transform: `translateX(${lado * 50}%)`, opacity: 0 }],
                  { duration: MITAD * 2, easing: "linear" });
  pase.animate([{ transform: "none" }, { transform: lejos(90 * lado) }], { duration: MITAD, easing: "cubic-bezier(.5,0,.75,0)" })
    .finished.then(() => {
      cambiar();
      estrellas.velocidad(1);
      $(".fondos").animate([{ transform: "scale(1.12)" }, { transform: "none" }], { duration: 1000, easing: "cubic-bezier(.16,.84,.28,1)" });
      return pase.animate([{ transform: lejos(-90 * lado) }, { transform: "none" }], { duration: MITAD, easing: "cubic-bezier(.25,1,.5,1)" }).finished;
    })
    .catch(() => {})
    .finally(() => { girandoPase = false; });
}
todasLasCartas.forEach((c) => inclinable(c, 11, () => c.dataset.pos === "0"));

/* ================= Recorridos ================= */
/** En pantallas bajas el orbe no se muestra: se viaja hacia el título. */
const focoEntrada = () => ($("#orbe-entrada").offsetParent ? $("#orbe-entrada") : $("#entrada-titulo"));

function viajarAlMenuDesdeEntrada() {
  document.activeElement?.blur();
  return viajar({
    desde: "entrada", hacia: "menu", foco: focoEntrada(),
    alCruzar() {
      girarA(0); ponerBarra("menu");
      if (sinMovimiento.matches) return;
      // Las cartas llegan desde el fondo, una tras otra
      cartas.forEach((c) => animar(c,
        [{ transform: `translateZ(-1500px) rotateY(${-70 * (Math.abs(c.dataset.pos) === 1 ? c.dataset.pos : 0)}deg)`, opacity: 0 }, {}],
        { duration: 1100, delay: c.dataset.pos === "0" ? 60 : 220, easing: "cubic-bezier(.16,.84,.28,1)", fill: "backwards" }));
    },
  }).then((ok) => { if (ok) { cartas[indice].focus({ preventScroll: true, focusVisible: false }); setTimeout(prepararVisor, 900); } });
}

async function entrarASeccion(seccion) {
  const actualPantalla = cuerpo.dataset.pantalla;
  if (actualPantalla === seccion || viajando) return;
  if (actualPantalla !== "menu") { mostrarVista(seccion); return; }      // entre secciones el cambio es directo
  girarA(cartas.findIndex((c) => c.dataset.seccion === seccion));
  await viajar({ desde: "menu", hacia: "app", foco: cartas[indice].querySelector(".carta-logo"), alCruzar: () => mostrarVista(seccion) });
}

function volverAlMenu() {
  if (viajando) return;
  const seccion = cuerpo.dataset.pantalla;
  girarA(Math.max(0, cartas.findIndex((c) => c.dataset.seccion === seccion)));
  document.activeElement?.blur();
  quitarCamino();
  if (visor) { visor.girar(false); $("#btn-girar").setAttribute("aria-pressed", "false"); }
  return viajar({ desde: "app", hacia: "menu", foco: cartas[indice], dentro: false, alCruzar: () => ponerBarra("menu") });
}
$("#btn-menu").addEventListener("click", volverAlMenu);

function volverALaEntrada() {
  const desde = cuerpo.dataset.pantalla === "menu" ? "menu" : "app";
  quitarCamino();
  visor?.girar(false);
  return viajar({ desde, hacia: "entrada", foco: focoEntrada(), dentro: false, alCruzar() { cuerpo.dataset.acento = "sisbot"; ponerBarra("entrada"); } });
}

/** La llama mostrarVista() de app.js cada vez que cambia la sección visible. */
function alCambiarVista(vista) {
  if (cuerpo.dataset.pantalla === "entrada") return;
  ponerBarra(vista);
  cuerpo.dataset.acento = SECCIONES[vista].logo;
  refrescarEstrellas();
  if (vista !== "epis3d") { quitarCamino(); aulaPendiente = null; }
  $("#volver-chat").hidden = true;      // solo aparece si se llegó desde el chat
  if (vista === "epis3d") prepararVisor().then(() => {
    if (cuerpo.dataset.pantalla !== "epis3d") return;
    marcarVista("general");
    if (aulaPendiente) { visor?.irA("general", true); elegirAula(aulaPendiente); aulaPendiente = null; }
    else visor?.entrar();
  });
}

/* ================= Visor 3D ================= */
let visor = null, cargaVisor = null;
/** Espacio que ocupan los paneles, para centrar la maqueta en lo que queda libre. */
function margenes() {
  if (innerWidth > 760) return [258, 286, 0];
  const arriba = $("#buscar-aula"), abajo = $(".panel-3d:not(.panel-aulas)");
  return [0, 0, arriba.offsetTop + arriba.offsetHeight - abajo.offsetHeight];
}

function prepararVisor() {
  cargaVisor ??= new Promise((listo, fallo) => {
    const s = document.createElement("script");
    s.src = "edificio3d.js?v=17"; s.onload = listo; s.onerror = fallo;
    document.head.appendChild(s);
  }).then(() => {
    visor = EdificioEPISI.crear($("#visor"), { noche: true, alMover: () => marcarVista("") });
    pintarAulas();
    visor.margen(...margenes());
    addEventListener("resize", () => visor.margen(...margenes()));
  }).catch((e) => {
    console.error(e);
    $("#visor").innerHTML = '<p class="aviso-3d">No se pudieron iniciar los gráficos 3D. Activa la aceleración por hardware del navegador o prueba con Chrome o Edge.</p>';
  });
  return cargaVisor;
}
function marcarVista(n) {
  document.querySelectorAll("[data-vista3d]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.vista3d === n)));
}
document.querySelectorAll("[data-vista3d]").forEach((b) => b.addEventListener("click", () => { marcarVista(b.dataset.vista3d); visor?.irA(b.dataset.vista3d); }));
for (const id of ["noche", "girar"]) {
  const b = $(`#btn-${id}`);
  b.addEventListener("click", () => {
    const si = b.getAttribute("aria-pressed") !== "true";
    b.setAttribute("aria-pressed", String(si)); visor?.[id](si);
  });
}

/* ================= Buscador de aulas ================= */
let aulaElegida = null, frenteAPuerta = false, aulaPendiente = null;

/** Botón "Ver camino en 3D" del chat. Sin `id` solo abre la maqueta con el buscador. */
function irAlAula(id) {
  if (viajando) return;
  aulaPendiente = id || null;
  mostrarVista("epis3d");
  $("#volver-chat").hidden = false;
}
$("#volver-chat").addEventListener("click", () => { mostrarVista("inicio"); bajar(); });
const sinTildes = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

function pintarAulas() {
  const pisos = ["Primer piso", "Segundo piso", "Tercer piso"];
  $("#aulas-lista").replaceChildren(...pisos.map((nombre, i) => {
    const grupo = document.createElement("div"), h = document.createElement("h4"), fila = document.createElement("div");
    grupo.className = "aulas-piso"; fila.className = "aulas-fila"; h.textContent = nombre;
    for (const s of EdificioEPISI.SALONES.filter((x) => x.piso === i + 1)) {
      const b = document.createElement("button"), n = document.createElement("b");
      b.className = "aula-btn"; b.dataset.aula = s.id; b.setAttribute("aria-pressed", "false");
      b.classList.toggle("corta", /^Aula/.test(s.nombre));
      b.dataset.busca = sinTildes(`${s.nombre} ${s.detalle} ${nombre} ${s.nombre.replace(/^Laboratorio (de )?/, "lab")}`);
      n.textContent = s.nombre; b.append(n);
      if (s.detalle) { const d = document.createElement("small"); d.textContent = s.detalle; b.append(d); }
      b.addEventListener("click", () => elegirAula(s.id));
      fila.append(b);
    }
    grupo.append(h, fila);
    return grupo;
  }));
}
function elegirAula(id) {
  const s = visor?.mostrarRuta(id);
  if (!s) return;
  aulaElegida = id; frenteAPuerta = false;
  marcarVista("");
  if ($("#btn-girar").getAttribute("aria-pressed") === "true") $("#btn-girar").click();
  document.querySelectorAll(".aula-btn").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.aula === id)));
  $("#guia-nombre").textContent = s.nombre; $("#guia-texto").textContent = s.guia;
  $("#guia-puerta").textContent = "Ver la puerta";
  $("#aula-guia").hidden = false;
  visor.margen(...margenes());
  document.querySelector(`[data-aula="${id}"]`).scrollIntoView({ block: "nearest", inline: "center" });
}
function quitarCamino() {
  if (!aulaElegida) return;
  aulaElegida = null;
  visor?.quitarRuta();
  document.querySelectorAll(".aula-btn").forEach((b) => b.setAttribute("aria-pressed", "false"));
  $("#aula-guia").hidden = true;
  visor?.margen(...margenes());
}
function filtrarAulas() {
  const palabras = sinTildes($("#aula-texto").value).split(/\s+/).filter(Boolean);
  let hay = 0;
  document.querySelectorAll(".aulas-piso").forEach((p) => {
    let aqui = 0;
    p.querySelectorAll(".aula-btn").forEach((b) => { b.hidden = !palabras.every((w) => b.dataset.busca.includes(w)); if (!b.hidden) aqui++; });
    p.hidden = !aqui; hay += aqui;
  });
  $("#aulas-vacio").hidden = hay > 0 || !visor;
}
$("#aula-texto").addEventListener("input", filtrarAulas);
$("#aula-texto").addEventListener("keydown", (e) => {
  if (e.key !== "Enter") return;
  const primera = document.querySelector(".aulas-piso:not([hidden]) .aula-btn:not([hidden])");
  if (primera && e.target.value.trim()) elegirAula(primera.dataset.aula);
});
$("#guia-puerta").addEventListener("click", (e) => {
  frenteAPuerta = !frenteAPuerta; marcarVista("");
  if (frenteAPuerta) visor.verPuerta(aulaElegida); else visor.verRuta();
  e.target.textContent = frenteAPuerta ? "Ver el camino" : "Ver la puerta";
});
$("#guia-quitar").addEventListener("click", () => { quitarCamino(); marcarVista("general"); visor.irA("general"); });

/* ================= Inicio ================= */
girarA(0);
refrescarEstrellas();

/** Si la sesión sigue abierta va directo al menú; si no, muestra el login. */
(async () => {
  let usuario = null, aviso = "";
  try {
    const r = await fetch("/api/sesion", { cache: "no-store" });
    const datos = await r.json();
    usuario = datos.usuario;
    if (!r.ok) aviso = datos.error || "";
  } catch { aviso = "No se pudo conectar con el servidor. ¿Está ejecutándose servidor.py?"; }
  cuerpo.classList.remove("comprobando");
  if (usuario) {
    abrirCuenta(usuario);
    activar("menu"); ponerBarra("menu"); refrescarEstrellas();
    setTimeout(prepararVisor, 900);
    return;
  }
  mostrarErrorEntrada(aviso);
  if (matchMedia("(hover: hover)").matches) $("#usuario").focus({ preventScroll: true });
  if (!sinMovimiento.matches) animar($("#pase"), [{ transform: "translateY(50px) rotateX(-14deg) scale(.92)", opacity: 0 }, {}], { duration: 900, easing: "cubic-bezier(.16,.84,.28,1)", fill: "backwards" });
})();
