"""Memoria de respuestas de la API de Claude (en PostgreSQL).

Cuando Claude responde una pregunta que se entiende sola, la respuesta se guarda.
Si otro estudiante pregunta lo mismo, se responde al instante y sin pagar la API,
aunque el servidor se haya reiniciado.

- Solo se guardan respuestas útiles (no los "no encontré información").
- Las preguntas de seguimiento ("¿y el ciclo 8?") no se guardan: dependen de la conversación.
- Se olvida todo cuando el administrador agrega, desactiva o elimina un documento,
  y cada respuesta vence a los MEMORIA_API_DIAS días (30 por defecto; 0 la apaga).
"""

from __future__ import annotations

import json
import re

from . import config
from .analisis import normalizar
from .respuesta import RespuestaRAG

ESQUEMA = """
CREATE TABLE IF NOT EXISTS respuestas_api (
    clave     TEXT PRIMARY KEY,
    pregunta  TEXT NOT NULL,
    texto     TEXT NOT NULL,
    fuentes   JSONB NOT NULL DEFAULT '[]',
    busquedas JSONB NOT NULL DEFAULT '[]',
    usos      INTEGER NOT NULL DEFAULT 0,
    creada    TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""
MAX_FILAS = 2000


def clave(pregunta: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", normalizar(pregunta)))[:300]


class RespuestasGuardadas:
    def __init__(self, abrir) -> None:
        self._abrir = abrir
        self.dias = config.leer_entero("MEMORIA_API_DIAS", 30)

    @property
    def activa(self) -> bool:
        return self.dias > 0

    def preparar(self) -> None:
        with self._abrir() as con:
            con.execute(ESQUEMA)

    def obtener(self, pregunta: str) -> RespuestaRAG | None:
        if not self.activa or len(clave(pregunta)) < 4:
            return None
        try:
            with self._abrir() as con:
                fila = con.execute(
                    "UPDATE respuestas_api SET usos = usos + 1 WHERE clave = %s"
                    " AND creada > now() - make_interval(days => %s) RETURNING texto, fuentes, busquedas",
                    (clave(pregunta), self.dias)).fetchone()
        except Exception as e:  # noqa: BLE001 - la memoria nunca debe tumbar el chat
            print(f"[memoria] {type(e).__name__}: {e}")
            return None
        if not fila:
            return None
        return RespuestaRAG(texto=fila["texto"], fuentes=fila["fuentes"] or [], busquedas=fila["busquedas"] or [],
                            stop_reason="memoria", motor="guardada")

    def guardar(self, pregunta: str, respuesta: RespuestaRAG) -> None:
        if not self.activa or len(clave(pregunta)) < 4:
            return
        try:
            with self._abrir() as con:
                con.execute(
                    "INSERT INTO respuestas_api (clave, pregunta, texto, fuentes, busquedas) VALUES (%s, %s, %s, %s, %s)"
                    " ON CONFLICT (clave) DO UPDATE SET texto = EXCLUDED.texto, fuentes = EXCLUDED.fuentes,"
                    " busquedas = EXCLUDED.busquedas, creada = now(), usos = 0",
                    (clave(pregunta), pregunta[:500], respuesta.texto,
                     json.dumps(respuesta.fuentes, ensure_ascii=False), json.dumps(respuesta.busquedas, ensure_ascii=False)))
                con.execute("DELETE FROM respuestas_api WHERE clave IN (SELECT clave FROM respuestas_api"
                            " ORDER BY creada DESC OFFSET %s)", (MAX_FILAS,))
        except Exception as e:  # noqa: BLE001
            print(f"[memoria] {type(e).__name__}: {e}")

    def olvidar(self, pregunta: str | None = None) -> None:
        """Sin pregunta: borra todo (los documentos cambiaron)."""
        try:
            with self._abrir() as con:
                if pregunta is None:
                    con.execute("DELETE FROM respuestas_api")
                else:
                    con.execute("DELETE FROM respuestas_api WHERE clave = %s", (clave(pregunta),))
        except Exception as e:  # noqa: BLE001
            print(f"[memoria] {type(e).__name__}: {e}")

    def listar(self) -> list[dict]:
        """Para el panel del administrador: lo más reutilizado primero."""
        with self._abrir() as con:
            filas = con.execute(
                "SELECT clave, pregunta, texto, fuentes, usos, creada,"
                " creada + make_interval(days => %s) AS vence FROM respuestas_api"
                " ORDER BY usos DESC, creada DESC", (self.dias,)).fetchall()
        return [{**f, "creada": f["creada"].isoformat(), "vence": f["vence"].isoformat(),
                 "fuentes": [x.get("title") or x.get("source") for x in (f["fuentes"] or []) if isinstance(x, dict)]}
                for f in filas]

    def borrar(self, clave_: object) -> None:
        with self._abrir() as con:
            con.execute("DELETE FROM respuestas_api WHERE clave = %s", (str(clave_),))

    def resumen(self) -> dict:
        try:
            with self._abrir() as con:
                fila = con.execute("SELECT count(*) AS guardadas, coalesce(sum(usos), 0) AS ahorradas"
                                   " FROM respuestas_api").fetchone()
            return {"guardadas": fila["guardadas"], "ahorradas": int(fila["ahorradas"])}
        except Exception:  # noqa: BLE001
            return {"guardadas": 0, "ahorradas": 0}
