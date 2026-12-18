"""Estadísticas de uso de SISBOT: suman a todos los usuarios y no guardan quién hizo qué.

- preguntas_hechas: cada pregunta distinta y cuántas veces se hizo.
- actividad_diaria: preguntas respondidas y sin respuesta de cada día.
- uso: segundos por sección en cada visita. La visita es un código al azar del
  navegador, sin relación con la cuenta.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from .local import FUERA_DE_ALCANCE, respuesta_rapida
from .pendientes import no_supo, resumir
from .respuesta import RespuestaRAG

ESQUEMA = """
CREATE TABLE IF NOT EXISTS preguntas_hechas (
    clave    TEXT PRIMARY KEY,
    pregunta TEXT NOT NULL,
    contexto TEXT NOT NULL DEFAULT '',
    veces    INTEGER NOT NULL DEFAULT 1,
    ultima   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS actividad_diaria (
    dia           DATE PRIMARY KEY,
    respondidas   INTEGER NOT NULL DEFAULT 0,
    sin_respuesta INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS uso (
    visita   TEXT NOT NULL,
    seccion  TEXT NOT NULL,
    dia      DATE NOT NULL,
    segundos INTEGER NOT NULL,
    PRIMARY KEY (visita, seccion)
);
CREATE INDEX IF NOT EXISTS uso_dia ON uso (dia);
"""
SECCIONES = ("sisbot", "episi3d", "ajustes")
DIAS_ACTIVIDAD, DIAS_USO = 14, 30
MAX_FILAS, MAX_FRECUENTES = 3000, 10
MAX_ENVIO = 120                 # segundos por sección que acepta cada aviso del navegador (llega cada 30 s)
_HORA_PERU = timezone(timedelta(hours=-5))
_RE_VISITA = re.compile(r"[a-f0-9-]{32,36}")


def hoy() -> date:
    return datetime.now(_HORA_PERU).date()


class Estadisticas:
    def __init__(self, abrir) -> None:
        """`abrir`: función que devuelve una conexión a PostgreSQL con filas como dict."""
        self._abrir = abrir

    def preparar(self) -> None:
        with self._abrir() as con:
            con.execute(ESQUEMA)
            con.execute("DELETE FROM uso WHERE dia < %s", (hoy() - timedelta(days=365),))

    def anotar(self, pregunta: str, historial: list[dict], respuesta: RespuestaRAG) -> None:
        """Cuenta la pregunta. Los saludos y los temas ajenos a la escuela no cuentan. Nunca interrumpe el chat."""
        try:
            if respuesta.stop_reason in ("atajo", "inyeccion") or respuesta_rapida(pregunta) \
                    or respuesta.texto.startswith(FUERA_DE_ALCANCE[:40]):
                return
            columna = "sin_respuesta" if no_supo(respuesta) else "respondidas"
            clave, texto, contexto = resumir(pregunta, historial)
            with self._abrir() as con:
                con.execute(f"INSERT INTO actividad_diaria (dia, {columna}) VALUES (%s, 1)"
                            f" ON CONFLICT (dia) DO UPDATE SET {columna} = actividad_diaria.{columna} + 1", (hoy(),))
                if len(clave) < 4:
                    return
                con.execute("INSERT INTO preguntas_hechas (clave, pregunta, contexto) VALUES (%s, %s, %s)"
                            " ON CONFLICT (clave) DO UPDATE SET veces = preguntas_hechas.veces + 1, ultima = now()",
                            (clave, texto, contexto))
                con.execute("DELETE FROM preguntas_hechas WHERE clave IN (SELECT clave FROM preguntas_hechas"
                            " ORDER BY veces DESC, ultima DESC OFFSET %s)", (MAX_FILAS,))
        except Exception as e:  # noqa: BLE001
            print(f"[estadisticas] No se pudo contar la pregunta: {type(e).__name__}: {e}")

    def limpiar_frecuentes(self) -> None:
        with self._abrir() as con:
            con.execute("DELETE FROM preguntas_hechas")

    def sumar_uso(self, visita: object, segundos: object) -> None:
        if not isinstance(visita, str) or not _RE_VISITA.fullmatch(visita) or not isinstance(segundos, dict):
            return
        filas = [(visita, s, hoy(), min(n, MAX_ENVIO)) for s in SECCIONES if type(n := segundos.get(s)) is int and n > 0]
        if filas:
            with self._abrir() as con, con.cursor() as cur:
                cur.executemany("INSERT INTO uso (visita, seccion, dia, segundos) VALUES (%s, %s, %s, %s)"
                                " ON CONFLICT (visita, seccion) DO UPDATE SET segundos = LEAST(uso.segundos + EXCLUDED.segundos, 43200)",
                                filas)

    def resumen(self) -> dict:
        ultimo = hoy()
        desde = ultimo - timedelta(days=DIAS_ACTIVIDAD - 1)
        desde_uso = ultimo - timedelta(days=DIAS_USO - 1)
        with self._abrir() as con:
            frecuentes = con.execute("SELECT pregunta, contexto, veces FROM preguntas_hechas"
                                     " ORDER BY veces DESC, ultima DESC LIMIT %s", (MAX_FRECUENTES,)).fetchall()
            por_dia = {f["dia"]: f for f in con.execute("SELECT * FROM actividad_diaria WHERE dia >= %s", (desde,))}
            uso = {f["seccion"]: int(f["total"]) for f in con.execute(
                "SELECT seccion, sum(segundos) AS total FROM uso WHERE dia >= %s GROUP BY seccion", (desde_uso,))}
            visitas = con.execute("SELECT count(DISTINCT visita) AS n FROM uso WHERE dia >= %s", (desde_uso,)).fetchone()["n"]
        dias = []
        for i in range(DIAS_ACTIVIDAD):
            f = por_dia.get(desde + timedelta(days=i), {})
            dias.append({"dia": (desde + timedelta(days=i)).isoformat(),
                         "respondidas": f.get("respondidas", 0), "sin_respuesta": f.get("sin_respuesta", 0)})
        # Promedio por visita: segundos de cada sección entre el total de visitas
        return {"frecuentes": frecuentes, "dias": dias,
                "uso": {"visitas": visitas, "dias": DIAS_USO,
                        "secciones": {s: uso.get(s, 0) / visitas if visitas else 0 for s in SECCIONES}}}
