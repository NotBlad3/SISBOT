"""Documentos de SISBOT para el administrador: ver, agregar PDF, desactivar y eliminar.

Un PDF aprobado se guarda en tres sitios:
    data/subidos/<id>.pdf           el original
    data/chunks/subido_<id>.jsonl   sus fragmentos (los lee también cargar_chunks.py)
    Qdrant                          los vectores con los que se busca
Desactivar un documento no borra nada: el buscador deja de usarlo
(data/desactivados.json) y se puede volver a activar.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import date
from typing import Callable

from cargar_chunks import a_payload, id_punto, texto_para_vector

from . import config
from .analisis import normalizar
from .pdf import leer_pdf

PREFIJO = "subido_"
ARCHIVO_APRENDIDAS = "aprendido.jsonl"     # respuestas que el administrador guardó desde el chat
DOCUMENTO_APRENDIDAS = "Respuestas aprobadas por la administración"
MAX_PREGUNTA_APRENDIDA = 500
MAX_RESPUESTA_APRENDIDA = 6000
MAX_TITULO = 120
VIDA_BORRADOR = 3600        # segundos que se conserva una vista previa sin aprobar


class ErrorDocumento(Exception):
    def __init__(self, estado: int, mensaje: str) -> None:
        super().__init__(mensaje)
        self.estado = estado
        self.mensaje = mensaje


def _id_documento(archivo: str, documento: str) -> str:
    return hashlib.sha256(f"{archivo}|{documento}".encode("utf-8")).hexdigest()[:16]


def _titulo_presentable(nombre: str) -> str:
    nombre = re.sub(r"\.pdf$", "", nombre.replace("\\", "/").rsplit("/", 1)[-1], flags=re.I)
    nombre = " ".join(nombre.replace("_", " ").split())[:MAX_TITULO]
    return nombre[:1].upper() + nombre[1:]


def _guardar(ruta, datos: bytes) -> None:
    """Escribe en un temporal y lo renombra: nunca queda un archivo a medias."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_bytes(datos)
    os.replace(temporal, ruta)


class Documentos:
    def __init__(self, buscador, al_cambiar: Callable[[], None] = lambda: None) -> None:
        self.buscador = buscador
        self.al_cambiar = al_cambiar          # p. ej. vaciar la caché de respuestas
        self._candado = threading.Lock()      # un cambio a la vez
        self._borradores: dict[str, dict] = {}

    # -- Consultar ----------------------------------------------------------------
    def _grupos(self) -> dict[str, dict]:
        grupos: dict[str, dict] = {}
        for activo, docs in ((True, self.buscador.docs), (False, self.buscador.inactivos)):
            for d in docs:
                p = d["payload"]
                archivo = str(p.get("fuente_archivo") or "")
                documento = str(p.get("documento") or archivo)
                clave = _id_documento(archivo, documento)
                g = grupos.setdefault(clave, {
                    "id": clave, "archivo": archivo, "documento": documento, "activo": activo,
                    "titulo": p.get("titulo_documento") or documento, "tipo": p.get("tipo_documento") or "",
                    "subido": archivo.startswith(PREFIJO), "fecha": p.get("fecha_subida"), "docs": [],
                })
                g["docs"].append(d)
        return grupos

    def listar(self) -> list[dict]:
        salida = [{**{k: v for k, v in g.items() if k != "docs"}, "fragmentos": len(g["docs"])}
                  for g in self._grupos().values()]
        # Primero los subidos (el más reciente arriba) y luego los originales.
        salida.sort(key=lambda g: normalizar(g["titulo"]))
        salida.sort(key=lambda g: g["fecha"] or "", reverse=True)
        return salida

    def _buscar(self, id_: object) -> dict:
        grupo = self._grupos().get(str(id_))
        if not grupo:
            raise ErrorDocumento(404, "Ese documento ya no existe. Actualiza la página.")
        return grupo

    def fragmentos(self, id_: object) -> dict:
        g = self._buscar(id_)
        docs = sorted(g["docs"], key=lambda d: (d["payload"].get("pagina_inicio") or 0, str(d["payload"].get("chunk_id"))))
        return {"titulo": g["titulo"], "fragmentos": [
            {"texto": d["payload"]["texto"], "pagina_inicio": d["payload"].get("pagina_inicio"),
             "pagina_fin": d["payload"].get("pagina_fin")} for d in docs]}

    # -- Agregar un PDF -------------------------------------------------------------
    def previsualizar(self, datos: bytes, nombre: str) -> dict:
        """Lee el PDF y guarda un borrador en memoria. Todavía no cambia nada en SISBOT."""
        leido = leer_pdf(datos)
        ahora = time.monotonic()
        self._borradores = {k: b for k, b in list(self._borradores.items())[-4:] if ahora - b["hora"] < VIDA_BORRADOR}
        clave = secrets.token_hex(8)
        self._borradores[clave] = {"hora": ahora, "datos": datos, "nombre": nombre, **leido}
        return {
            "borrador": clave, "titulo": _titulo_presentable(nombre) or leido["titulo"][:MAX_TITULO],
            "paginas": leido["paginas"], "avisos": leido["avisos"],
            "fragmentos": [{k: f[k] for k in ("texto", "pagina_inicio", "pagina_fin")} for f in leido["fragmentos"]],
        }

    def aprobar(self, clave: object, titulo: object, excluir: object, reemplaza: object,
                avisar: Callable[[int, int], None] = lambda hechos, total: None) -> dict:
        """Agrega el borrador a SISBOT y, si se pide, desactiva el documento que reemplaza."""
        borrador = self._borradores.get(str(clave))
        if not borrador:
            raise ErrorDocumento(410, "La vista previa venció. Vuelve a subir el PDF.")
        titulo = " ".join(titulo.split()) if isinstance(titulo, str) else ""
        if not titulo or len(titulo) > MAX_TITULO:
            raise ErrorDocumento(400, f"Escribe un nombre para el documento (hasta {MAX_TITULO} caracteres).")
        fuera = {i for i in excluir if isinstance(i, int)} if isinstance(excluir, list) else set()
        elegidos = [f for i, f in enumerate(borrador["fragmentos"]) if i not in fuera]
        if not elegidos:
            raise ErrorDocumento(400, "Deja marcado al menos un fragmento.")
        if not self._candado.acquire(blocking=False):
            raise ErrorDocumento(409, "Ya se está procesando otro cambio. Espera a que termine.")
        try:
            viejo = self._buscar(reemplaza) if reemplaza else None
            if any(g["activo"] and normalizar(g["titulo"]) == normalizar(titulo) and not (viejo and g["id"] == viejo["id"])
                   for g in self._grupos().values()):
                raise ErrorDocumento(409, "Ya hay un documento activo con ese nombre. Cámbialo o indica que lo reemplaza.")
            base = re.sub(r"[^a-z0-9]+", "_", normalizar(titulo)).strip("_")[:50] or "documento"
            id_archivo = f"{base}_{secrets.token_hex(3)}"
            chunks = self._armar_chunks(elegidos, id_archivo, titulo, borrador["nombre"])
            vectores = self.buscador.vectorizar([texto_para_vector(c) for c in chunks], avisar)

            ruta_chunks = config.CARPETA_CHUNKS / f"{PREFIJO}{id_archivo}.jsonl"
            ruta_pdf = config.CARPETA_SUBIDOS / f"{id_archivo}.pdf"
            try:
                _guardar(ruta_pdf, borrador["datos"])
                _guardar(ruta_chunks, "".join(json.dumps(
                    {k: v for k, v in c.items() if k != "_fuente"}, ensure_ascii=False) + "\n" for c in chunks).encode("utf-8"))
                self.buscador.agregar([id_punto(c) for c in chunks], vectores, [a_payload(c) for c in chunks])
            except Exception:
                ruta_chunks.unlink(missing_ok=True)
                ruta_pdf.unlink(missing_ok=True)
                try:
                    self.buscador.quitar([id_punto(c) for c in chunks])
                except Exception as e:  # noqa: BLE001 - Qdrant caído: lo importante es el primer error
                    print(f"[!] No se pudo limpiar la carga incompleta: {e}")
                raise
            if viejo:
                self._marcar(viejo, activo=False)
            self.buscador.recargar()
            self.al_cambiar()
            self._borradores.pop(str(clave), None)
            print(f"[docs] Agregado '{titulo}': {len(chunks)} fragmentos."
                  + (f" Reemplaza a '{viejo['titulo']}'." if viejo else ""))
            return {"titulo": titulo, "fragmentos": len(chunks)}
        finally:
            self._candado.release()

    @staticmethod
    def _armar_chunks(fragmentos: list[dict], id_archivo: str, titulo: str, nombre: str) -> list[dict]:
        hoy = date.today()
        anio = re.search(r"\b(20[0-4]\d)\b", titulo)
        chunks = []
        for f in fragmentos:
            ruta = " | ".join(x for x in (titulo, f["capitulo"], f["articulo"], f["titulo"]) if x)
            chunks.append({
                "chunk_id": f"{PREFIJO}{id_archivo}_s{f['seccion']:04d}_c{f['parte']:02d}",
                "texto": f["texto"],
                "texto_con_contexto": f"[{ruta}]\n{f['texto']}",
                "_fuente": f"{PREFIJO}{id_archivo}.jsonl",
                "metadata": {
                    "documento": titulo, "archivo_original": nombre, "tipo_documento": "PDF subido",
                    "anio": int(anio.group(1)) if anio else None,
                    "capitulo": f["capitulo"], "articulo": f["articulo"], "titulo": f["titulo"],
                    "pagina_inicio": f["pagina_inicio"], "pagina_fin": f["pagina_fin"],
                    "vigencia": f"Subido por la administración el {hoy:%d/%m/%Y}.",
                    "fecha_subida": time.strftime("%Y-%m-%dT%H:%M:%S"),
                },
            })
        return chunks

    # -- Guardar una respuesta del chat como pregunta frecuente ------------------------
    def aprender(self, pregunta: object, respuesta: object, fuentes: object, reemplaza: object = None) -> dict:
        """Agrega (o reemplaza) una pregunta frecuente en data/chunks/aprendido.jsonl y en Qdrant.

        El modelo local la responde después directamente, sin Qwen ni API. La revisa y
        aprueba el administrador: así un error de la API no se convierte en "verdad".
        `reemplaza`: chunk_id de una aprobada que se está editando (se borra si cambió la pregunta).
        """
        pregunta = " ".join(pregunta.split()) if isinstance(pregunta, str) else ""
        respuesta = respuesta.strip() if isinstance(respuesta, str) else ""
        if not pregunta or len(pregunta) > MAX_PREGUNTA_APRENDIDA:
            raise ErrorDocumento(400, f"Escribe la pregunta (hasta {MAX_PREGUNTA_APRENDIDA} caracteres).")
        if not respuesta or len(respuesta) > MAX_RESPUESTA_APRENDIDA:
            raise ErrorDocumento(400, f"Escribe la respuesta (hasta {MAX_RESPUESTA_APRENDIDA} caracteres).")
        fuentes = [f for f in fuentes if isinstance(f, dict)][:8] if isinstance(fuentes, list) else []
        titulos = [t for t in dict.fromkeys(str(f.get("title") or f.get("source") or "").strip() for f in fuentes) if t]
        derivado = [str(f["chunk_id"]) for f in fuentes if f.get("chunk_id")]
        # Sin saltos de línea dobles extra y sin la etiqueta que usa el formato.
        respuesta = re.sub(r"\n{3,}", "\n\n", respuesta.replace("Fuente original:", "Fuente:"))

        clave = re.sub(r"[^a-z0-9]+", " ", normalizar(pregunta)).strip()
        chunk_id = f"aprendido_{hashlib.sha1(clave.encode()).hexdigest()[:12]}"
        texto = f"Preguntas frecuentes: {pregunta}\nRespuesta: {respuesta}"
        if titulos:
            texto += f"\nFuente original: {'; '.join(titulos)}."
        hoy = date.today()
        chunk = {
            "chunk_id": chunk_id,
            "texto": texto,
            "texto_con_contexto": f"[{DOCUMENTO_APRENDIDAS} | {pregunta[:120]}]\n{texto}",
            "_fuente": ARCHIVO_APRENDIDAS,
            "metadata": {
                "titulo": pregunta[:120], "capitulo": "Respuestas aprobadas", "documento": DOCUMENTO_APRENDIDAS,
                "doc_id": "aprendido", "tipo_documento": "Preguntas frecuentes", "fecha_documento": None,
                "vigencia": f"Aprobada por la administración el {hoy:%d/%m/%Y} a partir de los documentos citados.",
                "observaciones": ["Respuesta del chat revisada y guardada por el administrador."],
                "derivado_de": derivado, "fecha_subida": time.strftime("%Y-%m-%dT%H:%M:%S"),
            },
        }
        if not self._candado.acquire(blocking=False):
            raise ErrorDocumento(409, "Ya se está procesando otro cambio. Espera a que termine.")
        try:
            vector = self.buscador.vectorizar([texto_para_vector(chunk)], lambda hechos, total: None)
            ruta = config.CARPETA_CHUNKS / ARCHIVO_APRENDIDAS
            quitar = {chunk_id} | ({str(reemplaza)} if isinstance(reemplaza, str) and reemplaza.startswith("aprendido_") else set())
            anteriores = self._lineas_aprendidas()
            lineas = [linea for linea, dato in anteriores if not dato or dato.get("chunk_id") not in quitar]
            reemplazada = len(lineas) < len(anteriores)
            viejo = quitar - {chunk_id}
            if viejo and any(dato and dato.get("chunk_id") in viejo for _, dato in anteriores):
                self.buscador.quitar([id_punto({"chunk_id": c}) for c in viejo])
            lineas.append(json.dumps({k: v for k, v in chunk.items() if k != "_fuente"}, ensure_ascii=False))
            _guardar(ruta, ("\n".join(lineas) + "\n").encode("utf-8"))
            self.buscador.agregar([id_punto(chunk)], vector, [a_payload(chunk)])
            self.buscador.recargar()
            print(f"[docs] Respuesta aprobada {'actualizada' if reemplazada else 'agregada'}: {pregunta[:80]!r}")
            return {"chunk_id": chunk_id, "reemplazada": reemplazada, "documentos": self.listar()}
        finally:
            self._candado.release()

    @staticmethod
    def _lineas_aprendidas() -> list[tuple[str, dict | None]]:
        ruta = config.CARPETA_CHUNKS / ARCHIVO_APRENDIDAS
        if not ruta.exists():
            return []
        salida = []
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if not linea.strip():
                continue
            try:
                salida.append((linea, json.loads(linea)))
            except json.JSONDecodeError:
                salida.append((linea, None))
        return salida

    def listar_aprendidas(self) -> list[dict]:
        """Las respuestas aprobadas, la más reciente primero, separadas en pregunta / respuesta / fuentes."""
        lista = []
        for _, dato in self._lineas_aprendidas():
            if not dato:
                continue
            m = re.match(r"Preguntas frecuentes:\s*(.*?)\nRespuesta:\s*(.*?)(?:\nFuente original:\s*(.*?)\.?\s*)?$",
                         dato.get("texto", ""), re.S)
            if not m:
                continue
            meta = dato.get("metadata", {})
            lista.append({"id": dato["chunk_id"], "pregunta": m.group(1).strip(), "respuesta": m.group(2).strip(),
                          "fuentes": [f.strip() for f in (m.group(3) or "").split(";") if f.strip()],
                          "derivado_de": meta.get("derivado_de") or [], "fecha": meta.get("fecha_subida")})
        lista.sort(key=lambda x: x["fecha"] or "", reverse=True)
        return lista

    def eliminar_aprendida(self, id_: object) -> None:
        id_ = str(id_)
        with self._candado:
            anteriores = self._lineas_aprendidas()
            lineas = [linea for linea, dato in anteriores if not dato or dato.get("chunk_id") != id_]
            if len(lineas) == len(anteriores):
                raise ErrorDocumento(404, "Esa respuesta ya no existe. Actualiza la página.")
            ruta = config.CARPETA_CHUNKS / ARCHIVO_APRENDIDAS
            _guardar(ruta, (("\n".join(lineas) + "\n") if lineas else "").encode("utf-8"))
            self.buscador.quitar([id_punto({"chunk_id": id_})])
            self.buscador.recargar()
            print(f"[docs] Respuesta aprobada eliminada: {id_}")

    # -- Activar, desactivar y eliminar ------------------------------------------------
    def _marcar(self, grupo: dict, activo: bool) -> None:
        lista = [x for x in config.leer_desactivados() if x != (grupo["archivo"], grupo["documento"])]
        if not activo:
            lista.append((grupo["archivo"], grupo["documento"]))
        _guardar(config.ARCHIVO_DESACTIVADOS, json.dumps(lista, ensure_ascii=False, indent=1).encode("utf-8"))

    def cambiar_estado(self, id_: object, activo: bool) -> None:
        with self._candado:
            grupo = self._buscar(id_)
            self._exigir_otro_activo(grupo, activo)
            self._marcar(grupo, activo)
            self.buscador.recargar()
            self.al_cambiar()

    def eliminar(self, id_: object) -> None:
        """Borra un PDF subido. Los documentos originales solo se pueden desactivar."""
        with self._candado:
            grupo = self._buscar(id_)
            if not grupo["subido"]:
                raise ErrorDocumento(403, "Los documentos originales no se eliminan, solo se desactivan.")
            self._exigir_otro_activo(grupo, activo=False)
            self.buscador.quitar([d["id"] for d in grupo["docs"]])
            (config.CARPETA_CHUNKS / grupo["archivo"]).unlink(missing_ok=True)
            id_archivo = grupo["archivo"][len(PREFIJO):-len(".jsonl")]
            (config.CARPETA_SUBIDOS / f"{id_archivo}.pdf").unlink(missing_ok=True)
            self._marcar(grupo, activo=True)       # ya no hace falta en la lista de desactivados
            self.buscador.recargar()
            self.al_cambiar()
            print(f"[docs] Eliminado '{grupo['titulo']}'.")

    def _exigir_otro_activo(self, grupo: dict, activo: bool) -> None:
        if not activo and grupo["activo"] and len(grupo["docs"]) >= len(self.buscador.docs):
            raise ErrorDocumento(409, "Es el único documento activo: SISBOT se quedaría sin información.")
