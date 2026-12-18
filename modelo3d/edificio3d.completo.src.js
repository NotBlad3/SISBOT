// Modelo 3D de la EPISI (UNS), construido por código con Three.js a partir de
// web/img/episi-fachada.jpg y web/img/episi-patio.jpg. Medidas aproximadas (metros).
// Ejes: +x = este, +z = hacia quien entra al patio, y = altura.
import * as THREE from "three";
// Para regenerar web/edificio3d.js tras editar este archivo (requiere Node.js), dentro de modelo3d/:
//   npm install three@0.187.0 esbuild
//   npx esbuild edificio3d.src.js --bundle --minify --format=iife --global-name=EdificioEPISI --charset=utf8 --outfile=../web/edificio3d.js
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

export const VISTAS = {
  general: { pos: [3, 17, 36], obj: [9.5, 2.2, -8] },
  fachada: { pos: [11.5, 2.4, 20], obj: [21.5, 4.6, 0] },
  patio:   { pos: [-0.8, 2.2, 14.5], obj: [0.2, 4.1, -12] },
  terraza: { pos: [6, 5.9, -1.5], obj: [20, 5.6, -16] },
  escaleras: { pos: [-0.6, 4.4, -20], obj: [-12, 4.3, -23.2] },
  banos: { pos: [-12.6, 9.2, -25.5], obj: [-18.3, 8.7, -28.6] },
  aulas:   { pos: [1.5, 9.6, -10.5], obj: [1.5, 5.6, -27] },
};

// Números pseudoaleatorios fijos: el modelo sale igual en cada carga.
let semilla = 7;
const azar = () => ((semilla = (semilla * 16807) % 2147483647) / 2147483647);

function lienzo(w, h, pintar) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  pintar(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

function crearMateriales() {
  const m = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.88, ...extra });

  // Adoquín en espiga
  const adoquin = lienzo(512, 512, (g, w, h) => {
    g.fillStyle = "#7d8386"; g.fillRect(0, 0, w, h);
    const u = 32;
    for (let y = -2; y < 18; y++) for (let x = -4; x < 20; x++) {
      const k = (((x - y) % 4) + 4) % 4;
      const s = 150 + Math.floor((((x * 7 + y * 13) % 16 + 16) % 16) * 1.1);
      g.fillStyle = `rgb(${s},${s + 4},${s + 6})`;
      if (k === 0) g.fillRect(x * u + 1.5, y * u + 1.5, 2 * u - 3, u - 3);
      if (k === 3) g.fillRect(x * u + 1.5, y * u + 1.5, u - 3, 2 * u - 3);
    }
  });
  adoquin.wrapS = adoquin.wrapT = THREE.RepeatWrapping;
  adoquin.repeat.set(24, 21.5);

  const pasto = lienzo(512, 512, (g, w, h) => {
    g.fillStyle = "#5f8f3a"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 9000; i++) {
      g.strokeStyle = `hsla(${84 + azar() * 24},${40 + azar() * 20}%,${26 + azar() * 22}%,.55)`;
      const x = azar() * w, y = azar() * h;
      g.beginPath(); g.moveTo(x, y); g.lineTo(x + azar() * 6 - 3, y - 4 - azar() * 7); g.stroke();
    }
  });
  pasto.wrapS = pasto.wrapT = THREE.RepeatWrapping;
  pasto.repeat.set(0.16, 0.16);

  const sintetico = lienzo(512, 512, (g, w, h) => {
    g.fillStyle = "#2c6b2f"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 16000; i++) {
      g.strokeStyle = `hsla(${118 + Math.random() * 14},${40 + Math.random() * 14}%,${18 + Math.random() * 17}%,.7)`;
      const x = Math.random() * w, y = Math.random() * h;
      g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.random() * 5 - 2.5, y - 3 - Math.random() * 5); g.stroke();
    }
  });
  sintetico.wrapS = sintetico.wrapT = THREE.RepeatWrapping;
  sintetico.repeat.set(0.45, 0.45);

  const madera = lienzo(256, 256, (g, w, h) => {
    for (let i = 0; i < 8; i++) {
      g.fillStyle = `hsl(${27 + azar() * 5},${52 + azar() * 10}%,${42 + azar() * 9}%)`;
      g.fillRect(i * 32, 0, 31, h);
      g.fillStyle = "#6d3f1c"; g.fillRect(i * 32 + 31, 0, 1, h);
    }
  });
  madera.wrapS = madera.wrapT = THREE.RepeatWrapping;
  madera.repeat.set(0.5, 0.5);

  const letrero = lienzo(1536, 512, (g, w, h) => {
    g.fillStyle = "#b5141f"; g.fillRect(0, 0, w, h);
    g.textAlign = "center"; g.textBaseline = "middle";
    g.font = "900 122px 'Arial Black', Arial, 'Liberation Sans', sans-serif";
    ["ESCUELA PROFESIONAL", "INGENIERIA DE SISTEMAS", "E INFORMATICA"].forEach((t, i) => {
      const y = 112 + i * 145;
      g.fillStyle = "#6f1118"; g.fillText(t, w / 2 + 6, y + 7, w - 70);
      g.fillStyle = "#f1f3f5"; g.fillText(t, w / 2, y, w - 70);
    });
  });

  const cartel = (texto, falda) => lienzo(256, 320, (g, w, h) => {
    g.fillStyle = "#1f4fb8"; g.fillRect(0, 0, w, h); g.strokeStyle = g.fillStyle = "#ffffff"; g.lineWidth = 6; g.strokeRect(10, 10, w - 20, h - 20);
    g.beginPath(); g.arc(128, 58, 23, 0, Math.PI * 2); g.fill();
    g.beginPath();
    if (falda) { g.moveTo(112, 88); g.lineTo(144, 88); g.lineTo(178, 188); g.lineTo(78, 188); } else g.rect(96, 88, 64, 88);
    g.fill(); g.fillRect(104, 170, 20, 74); g.fillRect(132, 170, 20, 74);
    if (!falda) { g.fillRect(78, 90, 13, 74); g.fillRect(165, 90, 13, 74); }
    g.font = "800 38px Arial, sans-serif"; g.textAlign = "center"; g.fillText(texto, 128, 290);
  });

  const rotuloAlmacen = lienzo(512, 174, (g, w, h) => {
    g.fillStyle = "#1f4fb8"; g.fillRect(0, 0, w, h); g.strokeStyle = g.fillStyle = "#ffffff"; g.lineWidth = 6; g.strokeRect(10, 10, w - 20, h - 20);
    g.font = "800 82px Arial, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("ALMACÉN", w / 2, h / 2 + 4, w - 50);
  });

  const vidrio = { roughness: 0.12, metalness: 0.55, envMapIntensity: 1.6, emissive: 0xffc98a, emissiveIntensity: 0 };
  return {
    adoquin: m(0xffffff, { map: adoquin }), pasto: m(0xffffff, { map: pasto }),
    sintetico: m(0xffffff, { map: sintetico, roughness: 1 }), mesa: m(0x9c5f38, { roughness: 0.6 }),
    madera: m(0xffffff, { map: madera, roughness: 0.6, side: THREE.DoubleSide }),
    banoVarones: m(0xffffff, { map: cartel("VARONES", false) }), banoDamas: m(0xffffff, { map: cartel("DAMAS", true) }),
    almacen: m(0xffffff, { map: rotuloAlmacen }),
    letrero: m(0xffffff, { map: letrero, roughness: 0.6 }),
    rojo: m(0xb5121d), baranda: m(0xa8131d, { roughness: 0.45 }),
    blanco: m(0xe4e4de), crema: m(0xd8ceb2), beige: m(0xc2b99c), zocalo: m(0x2c3033),
    gris: m(0x6d7176), grisPanel: m(0x787c81), grisClaro: m(0xb4bcc6),
    techo: m(0xd5d8d8, { roughness: 0.55, metalness: 0.2 }), ladrillo: m(0xa8452f),
    marco: m(0xa63c20, { roughness: 0.6 }), puerta: m(0xb5481f, { roughness: 0.55 }),
    vidrio: m(0x3b4a55, vidrio),                         // ventanas (se encienden de noche)
    vidrioNegro: m(0x222a31, { ...vidrio, emissive: 0xffc98a }),
    negro: m(0x17191b, { roughness: 0.6 }), concreto: m(0xb9b4a8), grada: m(0x77736a), poste: m(0x9aa0a3),
    acero: m(0xd4d9dd, { roughness: 0.25, metalness: 0.85, side: THREE.DoubleSide }),
    amarillo: m(0xe8b021), tronco: m(0x6b5443),
    hoja: m(0x2f5a20, { side: THREE.DoubleSide }), hojaClara: m(0x4c7a2c, { side: THREE.DoubleSide }), sombraHoja: m(0x23401a), arena: m(0xa49a82),
    yuca: m(0x4d7a4a, { side: THREE.DoubleSide }),
    foco: m(0xf7f7f2, { emissive: 0xffe2b0, emissiveIntensity: 0, roughness: 0.4 }),
    tachoCafe: m(0x3a2924), tachoVerde: m(0x1d4a38), tachoAzul: m(0x1d5fb4), tachoBlanco: m(0xe9ebea),
  };
}

function construir() {
  const mat = crearMateriales();
  const lotes = new Map();            // material -> geometrías; al final se funden (pocas llamadas de dibujo)
  const V = (x, y, z) => new THREE.Vector3(x, y, z);
  const focos = [];                  // puntos de luz para la noche

  function poner(nombre, geo, matriz) {
    if (geo.index) geo = geo.toNonIndexed();
    if (matriz) geo.applyMatrix4(matriz);
    if (!lotes.has(nombre)) lotes.set(nombre, []);
    lotes.get(nombre).push(geo);
  }
  const en = (x, y, z) => new THREE.Matrix4().makeTranslation(x, y, z);
  /** Caja por extremos: x0..x1, y0..y1, z0..z1 */
  const caja = (n, x0, x1, y0, y1, z0, z1) =>
    poner(n, new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0), en((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2));
  const cil = (n, x, z, y0, y1, r0, r1 = r0, lados = 20) =>
    poner(n, new THREE.CylinderGeometry(r1, r0, y1 - y0, lados), en(x, (y0 + y1) / 2, z));
  function tubo(n, a, b, r = 0.035, lados = 8) {
    const d = b.clone().sub(a);
    const q = new THREE.Quaternion().setFromUnitVectors(V(0, 1, 0), d.clone().normalize());
    poner(n, new THREE.CylinderGeometry(r, r, d.length(), lados),
      new THREE.Matrix4().compose(a.clone().add(b).multiplyScalar(0.5), q, V(1, 1, 1)));
  }
  /** Perfil en el plano xy extruido hacia atrás desde z */
  function perfil(n, puntos, z, fondo, agujero) {
    const s = new THREE.Shape(puntos.map(([x, y]) => new THREE.Vector2(x, y)));
    if (agujero) s.holes.push(agujero);
    poner(n, new THREE.ExtrudeGeometry(s, { depth: fondo, bevelEnabled: false, curveSegments: 20 }), en(0, 0, z - fondo));
  }
  function baranda(a, b, { n = "baranda", alto = 1.05, filas = [0.35, 0.7, 1.05], paso = 2.4, r = 0.04 } = {}) {
    for (const h of filas) tubo(n, V(a.x, a.y + h, a.z), V(b.x, b.y + h, b.z), r);
    const tramos = Math.max(1, Math.round(a.distanceTo(b) / paso));
    for (let i = 0; i <= tramos; i++) {
      const p = a.clone().lerp(b, i / tramos);
      tubo(n, p, V(p.x, p.y + alto, p.z), r * 1.15);
    }
  }
  /** Ventana con marco en una pared que mira a +x */
  function ventanaX(x, z0, z1, y0, y1, hojas = 1) {
    const f = 0.11;
    caja("vidrio", x - 0.05, x + 0.03, y0, y1, z0, z1);
    caja("marco", x - 0.05, x + 0.13, y1 - f, y1, z0, z1); caja("marco", x - 0.05, x + 0.13, y0, y0 + f, z0, z1);
    caja("marco", x - 0.05, x + 0.13, y0, y1, z0, z0 + f); caja("marco", x - 0.05, x + 0.13, y0, y1, z1 - f, z1);
    for (let i = 1; i < hojas; i++) { const z = z0 + ((z1 - z0) * i) / hojas; caja("negro", x, x + 0.06, y0, y1, z - 0.025, z + 0.025); }
  }
  /** Ventana alta con rejas en una pared que mira a +z */
  function ventanaZ(z, x0, x1, y0, y1) {
    const f = 0.08;
    caja("vidrio", x0, x1, y0, y1, z - 0.04, z + 0.03);
    caja("marco", x0, x1, y1 - f, y1, z, z + 0.1); caja("marco", x0, x1, y0, y0 + f, z, z + 0.1);
    caja("marco", x0, x0 + f, y0, y1, z, z + 0.1); caja("marco", x1 - f, x1, y0, y1, z, z + 0.1);
    for (let x = x0 + 0.22; x < x1 - 0.1; x += 0.2) caja("negro", x - 0.013, x + 0.013, y0, y1, z + 0.04, z + 0.07);
  }

  // ---------------------------------------------------------------- Suelo
  const suelo = new THREE.PlaneGeometry(78, 70); suelo.rotateX(-Math.PI / 2);
  poner("adoquin", suelo, en(8, 0, -6));
  const entorno = new THREE.CircleGeometry(170, 48); entorno.rotateX(-Math.PI / 2); poner("arena", entorno, en(8, -0.06, -6));
  // Jardín delantero, con sardinel amarillo
  const J = { x0: 8, x1: 44, z0: 6.6, z1: 26 };
  const jardin = new THREE.Shape([[J.x0, -J.z0], [J.x1, -J.z0], [J.x1, -J.z1], [J.x0, -J.z1]].map(([x, y]) => new THREE.Vector2(x, y)));
  const gj = new THREE.ExtrudeGeometry(jardin, { depth: 0.12, bevelEnabled: false }); gj.rotateX(-Math.PI / 2);
  poner("pasto", gj);
  caja("amarillo", J.x0 - 0.22, J.x0, 0, 0.15, J.z0 - 0.22, J.z1);
  caja("amarillo", J.x0, J.x1, 0, 0.15, J.z0 - 0.22, J.z0);
  // Veredas de concreto del patio
  caja("concreto", -8.6, 5.6, 0, 0.05, -23.5, -5.6);

  // ---------------------------------------------------------------- Pabellón de la escuela (muro rojo + terraza)
  const R = { x0: 7, x1: 26, zN: -24.8, piso: 4.1 };
  caja("rojo", R.x0 + 0.25, R.x1, 0, 4.35, -0.3, 0);
  caja("blanco", R.x0, R.x0 + 0.25, 0, 4.35, -0.32, 0.02);
  caja("blanco", R.x0, R.x1, 3.55, R.piso, R.zN, -0.3);                 // losa de la terraza
  caja("crema", 8.7, R.x1, 0, 3.55, -23.2, -9.4);                       // ambientes cerrados
  caja("beige", 8.66, 8.7, 0, 1.3, -23.2, -9.4);
  caja("vidrioNegro", 8.7, 8.82, 0.12, 3.3, -9.3, -0.4);                // mampara hacia el patio
  caja("zocalo", 8.62, 8.9, 0, 0.12, -9.3, -0.3);
  caja("blanco", 8.6, 8.95, 3.3, 3.55, -9.4, -0.3);
  for (const z of [-9.3, -7.1, -5.8, -4.5, -2.4, -0.45]) caja("negro", 8.64, 8.72, 0.1, 3.3, z - 0.04, z + 0.04);
  caja("negro", 8.64, 8.72, 2.45, 2.53, -9.3, -0.4);
  caja("baranda", 8.5, 8.7, 0.8, 1.7, -11.4, -10.5); caja("blanco", 8.47, 8.5, 0.95, 1.55, -11.25, -10.65);  // gabinete contra incendios
  for (let z = -2.5; z > R.zN; z -= 3.6) caja("blanco", 7, 8.7, 3.2, 3.55, z - 0.15, z + 0.15);             // vigas del volado
  // Letrero
  caja("rojo", 13.75, 19.45, 1.98, 3.72, 0, 0.1);
  const rot = new THREE.PlaneGeometry(5.6, 1.66); poner("letrero", rot, en(16.6, 2.85, 0.115));
  // Ventanita alta del muro
  caja("marco", 24.1, 25.1, 2.75, 3.35, 0, 0.08); caja("negro", 24.2, 25, 2.84, 3.26, 0.02, 0.1);

  // Terraza: columnas (mitad beige, mitad blanca), barandas y techo con cielo raso de madera
  const columna = (x, z) => { cil("crema", x, z, R.piso, 6.2, 0.32); cil("blanco", x, z, 6.2, 7.75, 0.325); };
  for (const x of [8, 13.6, 19.2, 25.3]) columna(x, -0.6);
  for (const z of [-6, -11.4, -16.8, -21.6]) columna(8, z);
  baranda(V(7.15, 4.35, -0.15), V(25.9, 4.35, -0.15));
  baranda(V(7.15, R.piso, -0.15), V(7.15, R.piso, R.zN + 2.2));
  // Ambiente del segundo nivel: su frente corre en diagonal (planta triangular)
  const D0 = V(12.5, R.piso, -21), D1 = V(24, R.piso, -7);
  const planta = new THREE.Shape([[D0.x, -D0.z], [D1.x, -D1.z], [25.7, 7], [25.7, 22], [12.5, 22]].map(([x, y]) => new THREE.Vector2(x, y)));
  const gp = new THREE.ExtrudeGeometry(planta, { depth: 7.7 - R.piso, bevelEnabled: false }); gp.rotateX(-Math.PI / 2);
  poner("crema", gp, en(0, R.piso, 0));
  const largo = D0.distanceTo(D1), giroD = new THREE.Matrix4().makeRotationY(-Math.atan2(D1.z - D0.z, D1.x - D0.x)).setPosition(D0);
  /** Caja sobre el muro diagonal: a0..a1 a lo largo, y0..y1 desde el piso, sale `s` metros */
  const enDiagonal = (n, a0, a1, y0, y1, s) => { const g = new THREE.BoxGeometry(a1 - a0, y1 - y0, s); g.translate((a0 + a1) / 2, (y0 + y1) / 2, s / 2); poner(n, g, giroD); };
  enDiagonal("beige", 0, largo, 0, 1.1, 0.03);
  // Pared sin puertas ni ventanas: 5 luces arriba y 3 tomacorrientes abajo
  for (const a of [2.6, 6.2, 9.8, 13.4, 17]) { enDiagonal("negro", a - 0.24, a + 0.24, 2.72, 2.84, 0.16); enDiagonal("foco", a - 0.2, a + 0.2, 2.66, 2.72, 0.14); }
  for (const a of [5, 14]) focos.push(Object.assign(V(a, 1.7, 2.6).applyMatrix4(giroD), { fuerza: 0.42 }));
  for (const a of [8, 11.6, 15.2]) {
    enDiagonal("blanco", a - 0.1, a + 0.1, 0.36, 0.49, 0.05);
    for (const d of [-0.045, 0.045]) enDiagonal("negro", a + d - 0.018, a + d + 0.018, 0.41, 0.44, 0.054);
  }
  // Pasto sintético en todo el piso de la terraza
  const cesped = new THREE.Shape([[7.25, 0.35], [25.95, 0.35], [25.95, 22], [25.7, 22], [25.7, 7], [D1.x, -D1.z], [D0.x, -D0.z], [12.5, 22], [12, 22], [12, 22.4], [7.25, 22.4]].map(([x, y]) => new THREE.Vector2(x, y)));
  const gc = new THREE.ExtrudeGeometry(cesped, { depth: 0.04, bevelEnabled: false }); gc.rotateX(-Math.PI / 2);
  poner("sintetico", gc, en(0, R.piso, 0));
  // Mesa circular con dos sillas
  const M = V(13.8, R.piso + 0.04, -5.7);
  cil("mesa", M.x, M.z, M.y + 0.71, M.y + 0.76, 0.75, 0.75, 40); cil("negro", M.x, M.z, M.y + 0.04, M.y + 0.71, 0.05); cil("mesa", M.x, M.z, M.y, M.y + 0.04, 0.42, 0.42, 32);
  for (const ang of [0.75, 0.75 + Math.PI]) {
    const base = new THREE.Matrix4().makeRotationY(ang).setPosition(M);      // la silla mira hacia la mesa (-x local)
    const parte = (n, x0, x1, y0, y1, z0, z1) => { const g = new THREE.BoxGeometry(x1 - x0, y1 - y0, z1 - z0); g.translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2); poner(n, g, base); };
    parte("mesa", 0.72, 1.17, 0.43, 0.47, -0.23, 0.23); parte("mesa", 1.13, 1.17, 0.62, 0.92, -0.23, 0.23);
    for (const z of [-0.2, 0.2]) { parte("negro", 0.75, 0.785, 0, 0.43, z - 0.0175, z + 0.0175); parte("negro", 1.125, 1.16, 0, 0.9, z - 0.0175, z + 0.0175); }
  }
  perfil("blanco", [[5.5, 7.32], [8.2, 7.86], [26, 7.86], [26, 8.3], [8.2, 8.3], [5.5, 7.55]], 0.45, 0.14); // frente del techo
  perfil("techo", [[5.5, 7.4], [8.2, 7.94], [26, 7.94], [26, 8.26], [8.2, 8.26], [5.5, 7.51]], 0.31, 23);
  const cielo = new THREE.PlaneGeometry(17.8, 22.9); cielo.rotateX(Math.PI / 2); poner("madera", cielo, en(17.1, 7.9, -11.15));
  const alero = new THREE.PlaneGeometry(2.75, 22.9); alero.rotateX(Math.PI / 2); alero.rotateZ(Math.atan2(0.54, 2.7));
  poner("madera", alero, en(6.85, 7.63, -11.15));
  for (let z = 0.1; z > -22.6; z -= 0.45) tubo("techo", V(5.46, 7.52, z), V(8.2, 8.28, z), 0.05, 6);      // calamina
  caja("ladrillo", 8.2, 26, 8.3, 8.36, 0.33, 0.47);

  // ---------------------------------------------------------------- Volumen gris inclinado
  const P = { y: 1.1, z1: 3.8 };
  perfil("gris", [[26, 0], [33.6, 0], [33.6, 10.7], [32, 10.55], [26, 9.1]], 0.02, 15);
  perfil("vidrioNegro", [[33.6, P.y], [38.2, P.y], [34.5, 10.75], [33.6, 10.7]], -0.12, 14.6);
  perfil("gris", [[33.6, 5.35], [36.62, 5.35], [36.45, 5.8], [33.6, 5.8]], 0.03, 14.9);
  perfil("gris", [[33.6, 10.45], [34.62, 10.45], [34.5, 10.86], [33.6, 10.8]], 0.03, 14.9);
  tubo("gris", V(38.25, P.y, -0.05), V(34.55, 10.8, -0.05), 0.09);
  caja("grisPanel", 28.2, 30.6, 7.5, 8.6, 0.02, 0.08); caja("grisPanel", 29.6, 32.8, 3.6, 4.3, 0.02, 0.08);
  for (const y of [3, 6.2]) caja("zocalo", 26.02, 33.6, y, y + 0.025, 0.02, 0.035);
  for (const x of [34.9, 36.2]) caja("acero", x, x + 0.05, P.y, 3.7, -0.12, -0.06);
  // Atrio, gradas y rampa
  caja("zocalo", 24.6, 41, 0, P.y - 0.08, 0.02, P.z1); caja("concreto", 24.6, 41, P.y - 0.08, P.y, 0.02, P.z1 + 0.05);
  for (let i = 0; i < 6; i++) caja("concreto", 25.2, 30.6, 0, P.y - (i + 1) * (P.y / 7), P.z1, P.z1 + (i + 1) * 0.36);
  perfil("zocalo", [[30.6, 0], [30.9, 0], [30.9, P.y], [30.6, P.y]], P.z1 + 2.2, 2.2);
  perfil("zocalo", [[12.8, 0], [24.6, 0], [24.6, P.y - 0.02]], 2.1, 2.05);
  caja("acero", 34.9, 36.25, 3.65, 3.7, -0.12, -0.06);
  tubo("concreto", V(12.8, 0.02, 2.1), V(24.6, P.y, 2.1), 0.05);
  const losaRampa = new THREE.BoxGeometry(11.86, 0.06, 2.05); losaRampa.rotateZ(Math.atan2(P.y, 11.8)); poner("concreto", losaRampa, en(18.7, P.y / 2 + 0.02, 1.07));
  baranda(V(12.9, 0, 2.05), V(24.5, P.y, 2.05), { filas: [0.35, 0.65, 1], alto: 1, paso: 3 });
  const inox = { n: "acero", filas: [0.3, 0.5, 0.7, 0.95], alto: 0.95, paso: 1.4, r: 0.025 };
  baranda(V(30.75, P.y, P.z1), V(40.9, P.y, P.z1), inox);
  baranda(V(30.75, 0.05, P.z1 + 2.2), V(30.75, P.y, P.z1), inox);
  for (let i = 0; i < 6; i++) caja("concreto", 41 + i * 0.36, 41 + (i + 1) * 0.36, 0, P.y - (i + 1) * (P.y / 7), 0.6, 3.2);

  // ---------------------------------------------------------------- Pabellón de aulas (fondo, tres niveles)
  const A = { x0: -9, x1: 12, muro: -28.6, borde: -24.8, fondo: -37.4 };
  const pisos = [0.32, 4.1, 7.5], tope = 10.9;
  // Dos graditas: plataforma del primer piso en dos niveles (puntos x, z del borde)
  const nivel = (n, d, y0, y1) => {
    const borde = [[-20.5, A.muro], [A.x1, A.muro], [A.x1, -23.2], [8.7, -23.2], [8.7, -20.5 - d], [5.9 + d, -20.5 - d], [5.9 + d, -23.4 - d], [-8.2 - d, -23.4 - d], [-8.2 - d, -20.1 - d], [-9.95, -20.1 - d], [-9.95, -20.45], [-17, -20.45], [-17, A.borde], [-20.5, A.borde]];
    const g = new THREE.ExtrudeGeometry(new THREE.Shape(borde.map(([x, z]) => new THREE.Vector2(x, -z))), { depth: y1 - y0, bevelEnabled: false });
    g.rotateX(-Math.PI / 2); poner(n, g, en(0, y0, 0));
  };
  nivel("grada", 0, 0, 0.14); nivel("concreto", 0.05, 0.14, 0.16); nivel("grada", 0.36, 0.16, 0.3); nivel("concreto", 0.41, 0.3, 0.32);
  caja("crema", A.x0, A.x1, 0, tope - 0.03, A.fondo, A.muro);
  escaleras();
  caja("beige", A.x0, A.x1, 0, 1.3, A.muro, A.muro + 0.03);
  for (const y of pisos.slice(1)) caja("blanco", A.x0, A.x1, y - 0.42, y, A.muro, A.borde);
  caja("grisClaro", A.x0, A.x1 + 0.02, tope - 0.25, tope, A.fondo - 0.02, A.borde);
  caja("grisClaro", A.x0, A.x1, tope - 0.9, tope + 0.35, A.borde - 0.18, A.borde + 0.02);
  caja("ladrillo", A.x0, A.x1, tope + 0.35, tope + 0.42, A.borde - 0.22, A.borde + 0.06);
  const modulo = 7;
  for (let i = 0; i <= 3; i++) {
    const x = A.x0 + i * modulo;
    caja("grisClaro", x - 0.17, x + 0.17, 0, tope + 0.3, A.borde, A.borde + 0.36);
    if (i === 3) break;
    for (const y of pisos) {
      // Puertas alineadas en los tres pisos y separadas 8.25 m entre sí; el aula 3 deja espacio a su derecha.
      // [puerta, ventana 1, ventana 2, extintor], medidos desde el inicio de cada módulo
      const [p, v1, v2, e] = [[1.5, [2.9, 4.5], [4.8, 6.4], 2.75], [2.75, [0.5, 2.2], [4.2, 5.8], 4], [4, [0.4, 1.9], [2.2, 3.7], 5.25]][i];
      caja("puerta", x + p, x + p + 1, y, y + 2.15, A.muro, A.muro + 0.08);
      caja("marco", x + p - 0.1, x + p, y, y + 2.25, A.muro, A.muro + 0.12); caja("marco", x + p + 1, x + p + 1.1, y, y + 2.25, A.muro, A.muro + 0.12);
      caja("marco", x + p - 0.1, x + p + 1.1, y + 2.15, y + 2.25, A.muro, A.muro + 0.12);
      caja("acero", x + p + 0.82, x + p + 0.9, y + 1, y + 1.14, A.muro + 0.08, A.muro + 0.14);
      ventanaZ(A.muro, x + v1[0], x + v1[1], y + 1.75, y + 2.75); ventanaZ(A.muro, x + v2[0], x + v2[1], y + 1.75, y + 2.75);
      cil("baranda", x + e, A.muro + 0.12, y + 0.8, y + 1.3, 0.09);   // extintor
    }
    for (const y of pisos.slice(1)) if (!(y === 4.1 && x >= 5)) baranda(V(x + 0.1, y, A.borde + 0.02), V(x + modulo - 0.1, y, A.borde + 0.02));
  }
  baranda(V(A.x1 - 0.05, pisos[2], A.muro + 0.1), V(A.x1 - 0.05, pisos[2], A.borde), { paso: 2 });   // fin del pasillo del tercer piso
  // Almacenes del primer y segundo piso: cierran el extremo derecho del pasillo
  const L = { x0: A.x1, x1: 17 };
  caja("crema", L.x0, L.x1, 0, pisos[1] - 0.02, A.muro, -23.2); caja("crema", L.x0, L.x1, pisos[1] - 0.02, 7.3, A.muro, -22);
  caja("grisClaro", L.x0 + 0.02, L.x1 + 0.1, 7.3, 7.46, A.muro - 0.1, -22);
  caja("beige", L.x0 - 0.03, L.x0, 0, 1.3, A.muro, -23.2);
  for (const y of pisos.slice(0, 2)) {
    const z = -27.3, w = 1.15, x = L.x0;
    caja("puerta", x - 0.08, x, y, y + 2.15, z, z + w);
    caja("marco", x - 0.12, x, y, y + 2.25, z - 0.1, z); caja("marco", x - 0.12, x, y, y + 2.25, z + w, z + w + 0.1); caja("marco", x - 0.12, x, y + 2.15, y + 2.25, z - 0.1, z + w + 0.1);
    caja("acero", x - 0.14, x - 0.08, y + 1, y + 1.14, z + w - 0.18, z + w - 0.1);
    const g = new THREE.PlaneGeometry(1, 0.34); g.rotateY(-Math.PI / 2); poner("almacen", g, en(x - 0.04, y + 1.75, z + w + 0.68));
  }
  baranda(V(L.x1, R.piso, R.zN + 0.08), V(25.9, R.piso, R.zN + 0.08));                                // borde posterior de la terraza
  // ventanas de la fachada posterior (no documentada en fotos: repetición sencilla)
  for (let i = 0; i < 3; i++) for (const y of pisos) caja("vidrio", A.x0 + i * modulo + 1, A.x0 + i * modulo + 6, y + 1.5, y + 2.8, A.fondo - 0.04, A.fondo + 0.02);

  // ---------------------------------------------------------------- Pasillo y escaleras (esquina izquierda del fondo)
  function escaleras() {
    const E = { x0: -17, x1: -9, sur: -20.4, hall: -10.6, desc: -14.8, banos: -20.5 };
    // el pasillo sigue hacia la izquierda, más allá de la escalera, hasta los baños
    caja("crema", -24, E.x0, 0, tope - 0.03, A.borde, E.sur); caja("crema", -24, E.banos, 0, tope - 0.03, A.fondo, A.borde); caja("crema", E.banos, E.x1, 0, tope - 0.03, A.fondo, A.muro);
    caja("beige", E.banos, E.x1, 0, 1.3, A.muro, A.muro + 0.03); caja("beige", E.x0, E.x0 + 0.03, 0, 1.3, A.borde, E.sur); caja("beige", E.banos, E.banos + 0.03, 0, 1.3, A.muro, A.borde);
    caja("crema", E.x0, E.x1 - 0.02, 0, tope, E.sur - 0.02, E.sur + 0.02);
    // torre que cubre la escalera, un poco más alta que las aulas
    caja("crema", -24, E.x1, tope - 0.25, tope + 1.3, A.muro, E.sur); caja("grisClaro", E.x1 - 0.1, E.x1 + 0.08, tope - 0.7, tope + 0.35, A.borde, E.sur);
    caja("grisClaro", -24.1, E.x0, tope, tope + 0.35, A.fondo, A.muro); caja("grisClaro", E.x0, E.x1, tope, tope + 0.35, A.fondo, A.muro);
    caja("ladrillo", -24.08, E.x1 + 0.1, tope + 1.3, tope + 1.38, A.muro - 0.08, E.sur + 0.08);
    caja("grisClaro", E.x1 - 0.17, E.x1 + 0.17, 0, tope, E.sur - 0.34, E.sur);
    const zA = [-22.45, -20.42], zB = [-24.5, -22.65];         // ida: a la izquierda (visto desde el patio); vuelta: a la derecha, junto al pasillo
    // La escalera va cerrada por paredes de piso a techo: una hacia el pasillo y otra entre los dos tramos
    caja("crema", E.x0, E.hall, 0, tope - 0.2, A.borde + 0.02, zB[0] + 0.02);
    caja("crema", E.desc, E.hall, 0, tope - 0.2, zB[1] - 0.02, zA[0] + 0.02);
    caja("beige", E.x0, E.hall, 0, 1.3, A.borde - 0.01, A.borde + 0.02);
    for (let i = 0; i < 2; i++) {
      const y0 = pisos[i], y1 = pisos[i + 1], ym = (y0 + y1) / 2, n = 12, paso = (E.hall - E.desc) / n, alza = (ym - y0) / n;
      const tramo = (x, dir, y, [z0, z1]) => {
        for (let k = 0; k < n; k++) { const a = x + dir * k * paso, b = a + dir * paso; caja("concreto", Math.min(a, b), Math.max(a, b), Math.max(0, y + k * alza - 0.2), y + (k + 1) * alza, z0, z1); }
      };
      tramo(E.hall, -1, y0, zA);
      caja("concreto", E.x0, E.desc, ym - 0.22, ym, A.borde + 0.2, E.sur);          // descanso
      tramo(E.desc, 1, ym, zB);
      caja("blanco", E.banos, E.x1, y1 - 0.42, y1, A.muro, A.borde); caja("blanco", E.hall, E.x1, y1 - 0.42, y1, A.borde, E.sur); // pasillo de llegada
      baranda(V(E.x1 - 0.05, y1, A.borde + 0.4), V(E.x1 - 0.05, y1, E.sur - 0.35));
    }
    baranda(V(E.hall, pisos[2], zA[0]), V(E.hall, pisos[2], zA[1]), { paso: 1.8 });    // el último nivel ya no sube
    for (const y of pisos.slice(1)) { const c = V(-9.8, y - 0.52, -22.6); poner("foco", new THREE.SphereGeometry(0.14, 14, 10), en(c.x, c.y, c.z)); focos.push(c.clone().setY(c.y - 0.2)); }
    // Baños de cada piso, al fondo del pasillo: varones y damas
    for (const y of pisos) for (const [x, cartel] of [[-19.9, "banoVarones"], [-17.5, "banoDamas"]]) {
      caja("puerta", x, x + 0.95, y, y + 2.1, A.muro, A.muro + 0.08);
      caja("marco", x - 0.1, x, y, y + 2.2, A.muro, A.muro + 0.12); caja("marco", x + 0.95, x + 1.05, y, y + 2.2, A.muro, A.muro + 0.12); caja("marco", x - 0.1, x + 1.05, y + 2.1, y + 2.2, A.muro, A.muro + 0.12);
      caja("acero", x + 0.78, x + 0.86, y + 1, y + 1.14, A.muro + 0.08, A.muro + 0.14);
      ventanaZ(A.muro, x + 1.1, x + 1.9, y + 2.25, y + 2.75);
      poner(cartel, new THREE.PlaneGeometry(0.62, 0.78), en(x + 1.5, y + 1.65, A.muro + 0.04));
    }
  }

  // ---------------------------------------------------------------- Pabellón blanco (izquierda del patio)
  const B = { x0: -24, x1: -9, z0: -20.4, z1: 9 };
  caja("crema", B.x0, B.x1 - 0.9, 0, 3.9, B.z0, B.z1 - 0.6);
  caja("zocalo", B.x0 - 0.04, B.x1 - 0.84, 0, 0.55, B.z0, B.z1 - 0.54);
  caja("blanco", B.x0, B.x1, 3.9, 9.3, B.z0, B.z1);
  caja("crema", B.x0 + 0.3, B.x1 - 0.2, 9.3, 9.9, B.z0, B.z1 - 0.2);
  // parapeto gris inclinado, con ménsulas y remate
  perfil("grisClaro", [[B.x1 - 0.2, 8.95], [B.x1 + 0.45, 9.25], [B.x1 + 0.3, 10.5], [B.x1 - 0.2, 10.5]], B.z1, B.z1 - B.z0);
  caja("ladrillo", B.x1 - 0.25, B.x1 + 0.36, 10.5, 10.57, B.z0, B.z1);
  for (let z = B.z1 - 1; z > B.z0; z -= 3.2) caja("grisClaro", B.x1, B.x1 + 0.4, 8.75, 9.1, z - 0.18, z + 0.18);
  // ventanas dispersas: [z sur, ancho, y0, y1, hojas]
  for (const [z, w, y0, y1, h] of [
    [8, 4.2, 6.5, 8.4, 3], [2.8, 2.9, 5.7, 8.5, 2], [-0.6, 1.2, 7.1, 8.4, 1], [-0.7, 1.2, 4.9, 6.2, 1],
    [-2.6, 1.8, 5.7, 8.5, 1], [-5.2, 1.4, 7.2, 8.4, 1], [-5.4, 1.4, 4.7, 5.9, 1], [-7.6, 1.2, 5.9, 7.2, 1],
    [-9.9, 1.6, 7.1, 8.4, 1], [-10.1, 1.4, 4.7, 5.9, 1], [-12.3, 1.9, 5.5, 8.5, 2], [-15.4, 1.3, 7.1, 8.4, 1],
    [-15.6, 1.3, 4.8, 6.1, 1], [-17.8, 2.2, 5.8, 8.4, 2],
  ]) ventanaX(B.x1, z - w, z, y0, y1, h);
  for (const x of [-21.5, -17.5, -13.5]) {   // lado que da a la pista (no sale en las fotos)
    caja("marco", x - 1.5, x + 1.5, 5.6, 8.3, 9, 9.1); caja("vidrio", x - 1.4, x + 1.4, 5.7, 8.2, 9.02, 9.13); caja("negro", x - 0.025, x + 0.025, 5.7, 8.2, 9.05, 9.16);
  }
  const xb = B.x1 - 0.9;
  caja("negro", xb - 0.02, xb + 0.1, 0.1, 2.95, 0.4, 4); caja("vidrioNegro", xb + 0.06, xb + 0.13, 0.15, 2.8, 0.5, 3.9);
  caja("acero", xb + 0.12, xb + 0.17, 0.15, 2.8, 2.17, 2.23); caja("concreto", xb, xb + 0.5, 0, 0.12, 0.3, 4.1);
  ventanaX(xb, -4.2, -1.6, 1.9, 2.85, 2); ventanaX(xb, -12.5, -10, 1.9, 2.85, 2);
  caja("baranda", xb, xb + 0.14, 1, 1.5, -7.4, -7.2);
  for (const z of [-18, -8, 2]) caja("vidrio", B.x0 - 0.04, B.x0 + 0.02, 5.5, 8, z - 2.5, z + 2.5);
  // sellos ovalados de las mamparas
  const sello = (x, y, z, cara) => { const g = new THREE.TorusGeometry(0.3, 0.035, 8, 28); g.scale(0.72, 1, 1); g.rotateY(Math.PI / 2); poner("blanco", g, en(x + cara, y, z)); };
  sello(xb + 0.13, 1.6, 3.1, 0.02); sello(xb + 0.13, 1.6, 1.4, 0.02); sello(8.66, 1.6, -5.1, -0.03); sello(8.66, 1.6, -3.9, -0.03);

  // ---------------------------------------------------------------- Globo terráqueo de acero
  const G = V(0.4, 1.75, -2.6), rg = 1.3;
  caja("blanco", G.x - 1.6, G.x + 1.6, 0, 0.32, G.z - 1.6, G.z + 1.6);
  cil("acero", G.x, G.z, 0.3, 0.5, 0.14);
  const giro = new THREE.Matrix4().makeRotationZ(-0.4).setPosition(G);
  for (let i = 0; i < 9; i++) { const g = new THREE.TorusGeometry(rg, 0.016, 6, 56); g.rotateY((i * Math.PI) / 9); poner("acero", g, giro); }
  for (const lat of [-60, -40, -20, 0, 20, 40, 60]) {
    const a = THREE.MathUtils.degToRad(lat), g = new THREE.TorusGeometry(rg * Math.cos(a), 0.016, 6, 56);
    g.rotateX(Math.PI / 2); g.translate(0, rg * Math.sin(a), 0); poner("acero", g, giro);
  }
  // continentes simplificados: [longitud, latitud, ancho, alto] en grados
  for (const [lo, la, an, al] of [[-120, 58, 58, 26], [-112, 36, 38, 20], [-78, 2, 34, 22], [-72, -22, 22, 28], [-5, 18, 46, 26], [12, -12, 28, 34], [0, 52, 40, 18], [45, 56, 95, 26], [70, 30, 60, 26], [118, -18, 34, 20]]) {
    const g = new THREE.SphereGeometry(rg + 0.015, 12, 8, THREE.MathUtils.degToRad(lo + 180), THREE.MathUtils.degToRad(an), THREE.MathUtils.degToRad(90 - la - al / 2), THREE.MathUtils.degToRad(al));
    poner("acero", g, giro);
  }

  // ---------------------------------------------------------------- Mobiliario y plantas
  
  const farola = (x, z, h = 5.4) => {
    cil("concreto", x, z, 0, 0.5, 0.24); cil("poste", x, z, 0.5, h, 0.15, 0.09); cil("negro", x, z, h, h + 0.16, 0.13, 0.2);
    poner("foco", new THREE.SphereGeometry(0.27, 20, 14), en(x, h + 0.38, z)); focos.push(V(x, h + 0.38, z));
  };
  farola(2.6, -6.2, 5.8); farola(-2.6, -8.6); farola(-4.6, -13); farola(6, -6.8); farola(4.6, -16);
  farola(9.4, 8.2, 5.8); farola(27.5, 8, 5.4); farola(37.5, 7.4, 5.4);

  function banca(x, z) {
    const hueco = new THREE.Path(); hueco.absarc(x - 0.55, 0.27, 0.15, 0, Math.PI * 2, true);
    perfil("concreto", [[x - 1, 0.03], [x + 1, 0.03], [x + 1, 0.55], [x - 1, 0.55]], z + 0.3, 0.6, hueco);
  }
  banca(-1.6, -5.6); banca(-5, -10.4); banca(5.4, -9.4); banca(3.4, -19);

  function copa(n, x, y, z, r, aplastar = 0.85) {
    const g = new THREE.IcosahedronGeometry(r, 2), p = g.attributes.position, v = V(0, 0, 0);
    const f1 = azar() * 6, f2 = azar() * 6;
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i);
      const k = 1 + 0.13 * Math.sin(v.x * 4.1 / r + f1) * Math.cos(v.z * 4.7 / r + f2) + 0.1 * Math.sin(v.y * 6.3 / r + f1) + 0.05 * Math.sin(v.x * 13 / r + v.z * 11 / r);
      p.setXYZ(i, v.x * k, v.y * k * aplastar, v.z * k);
    }
    g.computeVertexNormals();
    if (n === "pasto") { poner(n, g, en(x, y, z)); return; }
    poner("sombraHoja", g.clone().scale(0.8, 0.8, 0.8), en(x, y, z));
    // hojas sueltas sobre la superficie de la copa
    const cant = Math.round(260 + 420 * Math.min(r, 2)), pos = [], nor = [], uv = [], t = 0.1 + 0.05 * r, dir = V(0, 0, 0), a = V(0, 0, 0), b = V(0, 0, 0);
    for (let i = 0; i < cant; i++) {
      const u = azar() * 2 - 1, f = azar() * Math.PI * 2, q = Math.sqrt(1 - u * u), d = r * (0.74 + azar() * 0.36);
      dir.set(q * Math.cos(f), u, q * Math.sin(f));
      const cx = x + dir.x * d, cy = y + dir.y * d * aplastar, cz = z + dir.z * d;
      a.set(azar() - 0.5, azar() - 0.5, azar() - 0.5).normalize().multiplyScalar(t); b.set(azar() - 0.5, azar() - 0.5, azar() - 0.5).cross(a).normalize().multiplyScalar(t * 0.55);
      const A1 = [cx - a.x, cy - a.y, cz - a.z], B1 = [cx + b.x, cy + b.y, cz + b.z], C1 = [cx + a.x, cy + a.y, cz + a.z], D1 = [cx - b.x, cy - b.y, cz - b.z];
      pos.push(...A1, ...B1, ...C1, ...A1, ...C1, ...D1);
      for (let k = 0; k < 6; k++) { nor.push(dir.x, dir.y + 0.25, dir.z); uv.push(0, 0); }
    }
    const h = new THREE.BufferGeometry();
    h.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3)); h.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3)); h.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
    poner(n, h);
  }
  function arbol(x, z, h, r, cant = 9, n = "hoja", aplastar = 0.85) {
    const base = V(x, 0, z), cruz = V(x + 0.15, h * 0.5, z);
    tubo("tronco", base, cruz, 0.06 * r + 0.06, 8);
    for (let i = 0; i < cant; i++) {
      const a = (i / cant) * Math.PI * 2 + azar() * 0.6, d = r * (i % 3 === 0 ? 0.25 : 0.68), y = h * (0.72 + azar() * 0.26);
      const c = V(x + Math.cos(a) * d, y, z + Math.sin(a) * d);
      tubo("tronco", cruz, c, 0.035 * r, 6);
      copa(i % 4 === 1 ? "hojaClara" : n, c.x, c.y, c.z, r * (0.42 + azar() * 0.16), aplastar);
    }
  }
  arbol(0.4, -14.5, 5.6, 2.9, 12);
  arbol(-5.9, -8.2, 4.1, 1.6, 8, "hojaClara");
  arbol(2.2, -21.2, 4.4, 1.3, 8);
  arbol(34, 14, 8.4, 4.4, 14, "hoja", 0.5);        // algarrobos del jardín
  arbol(41, 20, 9, 4.6, 13, "hojaClara", 0.5);
  function yuca(x, z, y, r) {
    if (y > 0.4) cil("tronco", x, z, 0, y, 0.12, 0.1, 8);
    for (let i = 0; i < 46; i++) {
      const g = new THREE.ConeGeometry(0.045, r, 3); g.translate(0, r / 2, 0); g.rotateZ(0.15 + azar() * 1.55); g.rotateY(azar() * Math.PI * 2);
      poner("yuca", g, en(x, y, z));
    }
  }
  yuca(-1.5, -7, 1.1, 1.1); yuca(0.2, -7.6, 1.2, 1.1); yuca(4.4, -8, 0.15, 1); yuca(5, -7.2, 0.15, 0.9);
  for (const [x, z, r] of [[4, -8.7, 0.6], [4.9, -8.3, 0.55], [3.6, -7.7, 0.45], [-6.6, -9.4, 0.5], [12, 9, 0.3], [17, 8, 0.35], [22, 9, 0.4]]) copa("hojaClara", x, r * 0.7, z, r);
  copa("pasto", 30, 0.05, 11, 2.4, 0.35);

  // Tachos de reciclaje
  caja("concreto", 8.1, 9.6, 0.1, 0.16, 7.2, 13);
  ["negro", "tachoCafe", "tachoVerde", "tachoAzul", "amarillo", "tachoBlanco"].forEach((color, i) => {
    const z = 7.7 + i * 0.88, g = new THREE.CylinderGeometry(0.42, 0.33, 0.95, 4, 1); g.rotateY(Math.PI / 4); g.scale(0.9, 1, 1);
    poner(color, g, en(8.75, 0.95, z));
    const t = new THREE.CylinderGeometry(0.2, 0.43, 0.34, 4, 1); t.rotateY(Math.PI / 4); t.scale(0.9, 1, 1); poner(color, t, en(8.75, 1.59, z));
    const b = new THREE.BoxGeometry(0.05, 0.2, 0.36); b.rotateZ(0.6); poner(color === "negro" ? "zocalo" : "negro", b, en(8.52, 1.6, z));
    cil("negro", 8.95, z, 0.1, 0.6, 0.05, 0.05, 8);
  });

  // Bicicleta apoyada en la rampa
  const bz = 2.45, rueda = (x) => { poner("negro", new THREE.TorusGeometry(0.33, 0.028, 8, 28), en(x, 0.36, bz)); for (let i = 0; i < 6; i++) { const a = (i * Math.PI) / 6, c = Math.cos(a) * 0.32, s = Math.sin(a) * 0.32; tubo("acero", V(x - c, 0.36 - s, bz), V(x + c, 0.36 + s, bz), 0.005, 4); } };
  rueda(17.2); rueda(18.25);
  for (const [a, b] of [[[17.2, 0.36], [17.55, 0.85]], [[17.2, 0.36], [17.65, 0.34]], [[17.65, 0.34], [17.52, 0.92]], [[17.65, 0.34], [18.08, 0.82]], [[17.55, 0.83], [18.06, 0.88]], [[18.04, 1.02], [18.25, 0.36]]])
    tubo("negro", V(a[0], a[1], bz), V(b[0], b[1], bz), 0.022, 6);
  tubo("negro", V(18.04, 1.02, bz - 0.27), V(18.04, 1.02, bz + 0.27), 0.018, 6); caja("negro", 17.4, 17.66, 0.92, 0.97, bz - 0.06, bz + 0.06);

  // ---------------------------------------------------------------- Fundir por material
  const grupo = new THREE.Group();
  const sinSombra = new Set(["adoquin", "pasto", "foco", "letrero", "arena", "sintetico"]);
  for (const [n, geos] of lotes) {
    const malla = new THREE.Mesh(mergeGeometries(geos), mat[n]);
    malla.name = n; malla.castShadow = !sinSombra.has(n); malla.receiveShadow = n !== "foco";
    grupo.add(malla); geos.forEach((g) => g.dispose());
  }
  return { grupo, mat, focos };
}

/** Crea el visor dentro de `caja`. Devuelve controles para la página. */
export function crear(contenedor, { vista = "general", noche = false, alMover } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  contenedor.appendChild(renderer.domElement);

  const escena = new THREE.Scene();
  const camara = new THREE.PerspectiveCamera(48, 1, 0.1, 400);
  const pmrem = new THREE.PMREMGenerator(renderer);
  escena.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

  const { grupo, mat, focos } = construir();
  escena.add(grupo);

  const hemi = new THREE.HemisphereLight(0xdcebff, 0x8a8578, 1);
  const sol = new THREE.DirectionalLight(0xfff1dc, 3);
  sol.position.set(-16, 34, 30); sol.target.position.set(8, 0, -8);
  sol.castShadow = true; sol.shadow.mapSize.set(4096, 4096); sol.shadow.bias = -0.0004; sol.shadow.normalBias = 0.04;
  Object.assign(sol.shadow.camera, { left: -46, right: 46, top: 40, bottom: -40, near: 1, far: 110 });
  escena.add(hemi, sol, sol.target);
  const luces = focos.map((p) => { const l = new THREE.PointLight(0xffd39a, 0, 17, 1.7); l.position.copy(p); l.userData.fuerza = p.fuerza ?? 1; escena.add(l); return l; });

  const controles = new OrbitControls(camara, renderer.domElement);
  Object.assign(controles, { enableDamping: true, dampingFactor: 0.08, maxPolarAngle: Math.PI / 2 - 0.02, minDistance: 3, maxDistance: 85, autoRotateSpeed: 0.7 });

  // Solo se dibuja cuando algo cambia: deja la GPU libre para el modelo local (Ollama).
  let pendiente = 0, vuelo = null;
  const pedir = () => { if (!pendiente) pendiente = requestAnimationFrame(cuadro); };
  function cuadro(t) {
    pendiente = 0;
    if (vuelo) {
      vuelo.t0 ??= t;
      const k = Math.min(1, (t - vuelo.t0) / vuelo.ms), e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2;
      camara.position.lerpVectors(vuelo.p0, vuelo.p1, e); controles.target.lerpVectors(vuelo.o0, vuelo.o1, e);
      if (vuelo.arco) camara.position.y += Math.sin(e * Math.PI) * vuelo.arco;
      if (k >= 1) vuelo = null;
    }
    controles.update();
    if (camara.position.y < 0.6) camara.position.y = 0.6;
    renderer.render(escena, camara);
    if (vuelo || controles.autoRotate) pedir();
  }
  controles.addEventListener("change", pedir);
  controles.addEventListener("start", () => { vuelo = null; alMover?.(); });

  const ajustar = () => {
    const w = contenedor.clientWidth, h = contenedor.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h); camara.aspect = w / h;
    camara.fov = w / h < 1 ? 66 : 48;           // en celular vertical abre el ángulo
    camara.updateProjectionMatrix(); pedir();
  };
  const observador = new ResizeObserver(ajustar); observador.observe(contenedor);

  const api = {
    irA(nombre, inmediato = false) {
      const v = VISTAS[nombre]; if (!v) return;
      const p1 = new THREE.Vector3(...v.pos), o1 = new THREE.Vector3(...v.obj);
      if (inmediato || matchMedia("(prefers-reduced-motion: reduce)").matches) { vuelo = null; camara.position.copy(p1); controles.target.copy(o1); }
      else vuelo = { p0: camara.position.clone(), p1, o0: controles.target.clone(), o1, ms: 1500, arco: Math.min(9, camara.position.distanceTo(p1) * 0.15) };
      pedir();
    },
    noche(si) {
      escena.background = new THREE.Color(si ? 0x070c1f : 0x9fc3e6);
      escena.fog = new THREE.Fog(escena.background, si ? 55 : 80, si ? 130 : 190);
      escena.environmentIntensity = si ? 0.12 : 0.45;
      hemi.intensity = si ? 0.5 : 1; hemi.color.set(si ? 0x5b7fd6 : 0xdcebff); hemi.groundColor.set(si ? 0x141a30 : 0x8a8578);
      sol.intensity = si ? 0.55 : 2.5; sol.color.set(si ? 0x8fb0ff : 0xfff1dc);
      luces.forEach((l) => { l.intensity = si ? 38 * l.userData.fuerza : 0; l.visible = si; });
      mat.foco.emissiveIntensity = si ? 3 : 0; mat.vidrio.emissiveIntensity = si ? 0.75 : 0; mat.vidrioNegro.emissiveIntensity = si ? 0.1 : 0;
      renderer.toneMappingExposure = si ? 1.15 : 0.82;
      renderer.shadowMap.needsUpdate = true; pedir();
    },
    girar(si) { controles.autoRotate = si; pedir(); },
    destruir() { cancelAnimationFrame(pendiente); observador.disconnect(); controles.dispose(); renderer.dispose(); renderer.domElement.remove(); },
  };
  ajustar(); api.noche(noche); api.irA(vista, true);
  return api;
}
