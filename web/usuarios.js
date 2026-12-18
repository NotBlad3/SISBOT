"use strict";
/* Panel del administrador, dentro de Historial y ajustes: crear cuentas de estudiante.
   Usa nodo, cuantos, pedir y leerRespuesta de archivos.js, y enviarAdmin y avisarEn de estadisticas.js. */

async function cargarUsuarios() {
  avisarEn("#aviso-usuarios", "");
  try {
    pintarUsuarios((await leerRespuesta(await pedir("/api/admin/usuarios"))).usuarios);
  } catch (e) { avisarEn("#aviso-usuarios", e.message, true); }
}

function pintarUsuarios(lista) {
  const alumnos = lista.filter((u) => u.rol !== "admin").reverse();       // las más nuevas primero
  $("#usuarios-total").textContent = alumnos.length ? cuantos(alumnos.length, "cuenta de estudiante", "cuentas de estudiante") : "Aún no hay cuentas de estudiante";
  $("#usuarios").replaceChildren(...alumnos.map((u) => {
    const li = nodo("li", "doc usuario"), info = nodo("div");
    info.append(nodo("strong", "", u.nombre), nodo("small", "", u.usuario));
    li.append(info, nodo("small", "", u.ultimo_ingreso
      ? `Entró el ${new Date(u.ultimo_ingreso).toLocaleDateString("es-PE", { day: "numeric", month: "short" })}` : "Aún no entra"));
    return li;
  }));
}

$("#form-usuario").addEventListener("submit", async (e) => {
  e.preventDefault();
  const boton = $("#btn-crear-usuario");
  if (boton.disabled) return;
  boton.disabled = true;
  try {
    const { creado, usuarios } = await enviarAdmin("/api/admin/usuarios", {
      nombre: $("#nuevo-nombre").value, usuario: $("#nuevo-usuario").value, clave: $("#nueva-clave").value,
    });
    pintarUsuarios(usuarios);
    e.target.reset();
    avisarEn("#aviso-usuarios", `Cuenta creada para ${creado.nombre}. Entrégale su usuario (${creado.usuario}) y la contraseña que le pusiste.`);
    $("#nuevo-nombre").focus();
  } catch (error) { avisarEn("#aviso-usuarios", error.message, true); }
  boton.disabled = false;
});
