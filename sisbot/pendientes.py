"""Preguntas que SISBOT no supo responder, para que el administrador sepa qué PDF falta.

Se guardan en la misma base de las cuentas, sin anotar quién preguntó. Las que
dicen lo mismo con otras palabras de relleno se suman en una sola fila.
"""

from __future__ import annotations

import re

from .analisis import normalizar, tokenizar
from .respuesta import RespuestaRAG

ESQUEMA = """
CREATE TABLE IF NOT EXISTS preguntas_pendientes (
    id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    clave    TEXT NOT NULL UNIQUE,
    pregunta TEXT NOT NULL,
    contexto TEXT NOT NULL DEFAULT '',
    veces    INTEGER NOT NULL DEFAULT 1,
    resuelta BOOLEAN NOT NULL DEFAULT false,
    ultima   TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""
MAX_TEXTO = 300
MAX_FILAS = 500

_RE_NO_SUPO = re.compile(r"\bno (encontre|hay|tengo|dispongo de|cuento con) (suficiente )?(informacion|evidencia|datos)\b")
_PREGUNTAN = {"donde": "donde", "quien": "quien", "quienes": "quien", "cuanto": "cuanto", "cuanta": "cuanto",
              "cuantos": "cuanto", "cuantas": "cuanto"}       # tokenizar() las quita, pero cambian el sentido
_RE_SEGUIMIENTO = re.compile(r"\W*(y|e|tambien|ademas)\b")


def no_supo(respuesta: RespuestaRAG) -> bool:
    """True si la respuesta es un "no encontré información" (no si la pregunta es de otro tema)."""
    if respuesta.stop_reason in ("sin_resultados", "sin_evidencia", "limite_busquedas"):
        return True
    return bool(_RE_NO_SUPO.search(normalizar(respuesta.texto)[:160]))


def _clave(texto: str) -> str:
    palabras = normalizar(texto)
    tokens = set(tokenizar(texto)) | {_PREGUNTAN[p] for p in re.findall(r"[a-z]+", palabras) if p in _PREGUNTAN}
    return " ".join(sorted(tokens))[:MAX_TEXTO]


def resumir(pregunta: str, historial: list[dict]) -> tuple[str, str, str]:
    """(clave para agrupar, pregunta, pregunta anterior si hace falta para entenderla)."""
    pregunta = " ".join(pregunta.split())[:MAX_TEXTO]
    contexto = ""
    # "¿Y cuánto cuesta?" no se entiende sola: se guarda con la pregunta anterior
    if _RE_SEGUIMIENTO.match(normalizar(pregunta)) or len(tokenizar(pregunta)) <= 1:
        contexto = next((" ".join(m["content"].split())[:MAX_TEXTO]
                         for m in reversed(historial) if m["role"] == "user"), "")
    return _clave(f"{contexto} {pregunta}"), pregunta, contexto


class Pendientes:
    def __init__(self, abrir) -> None:
        """`abrir`: función que devuelve una conexión a PostgreSQL con filas como dict."""
        self._abrir = abrir

    def preparar(self) -> None:
        with self._abrir() as con:
            con.execute(ESQUEMA)

    def anotar(self, pregunta: str, historial: list[dict], respuesta: RespuestaRAG) -> None:
        """Guarda la pregunta si quedó sin respuesta. Nunca interrumpe el chat."""
        try:
            if not no_supo(respuesta):
                return
            clave, pregunta, contexto = resumir(pregunta, historial)
            if len(clave) < 4:
                return
            with self._abrir() as con:
                con.execute(
                    "INSERT INTO preguntas_pendientes (clave, pregunta, contexto) VALUES (%s, %s, %s)"
                    " ON CONFLICT (clave) DO UPDATE SET veces = preguntas_pendientes.veces + 1,"
                    " ultima = now(), resuelta = false", (clave, pregunta, contexto))
                con.execute("DELETE FROM preguntas_pendientes WHERE id IN"
                            " (SELECT id FROM preguntas_pendientes ORDER BY resuelta, ultima DESC OFFSET %s)", (MAX_FILAS,))
        except Exception as e:  # noqa: BLE001
            print(f"[pendientes] No se pudo guardar la pregunta: {type(e).__name__}: {e}")

    def listar(self) -> list[dict]:
        with self._abrir() as con:
            filas = con.execute("SELECT id, pregunta, contexto, veces, resuelta, ultima FROM preguntas_pendientes"
                                " ORDER BY resuelta, veces DESC, ultima DESC").fetchall()
        return [{**f, "ultima": f["ultima"].isoformat()} for f in filas]

    def buscar(self, id_: object) -> dict | None:
        if not isinstance(id_, int):
            return None
        with self._abrir() as con:
            return con.execute("SELECT pregunta, contexto FROM preguntas_pendientes WHERE id = %s", (id_,)).fetchone()

    def marcar(self, id_: object, resuelta: bool) -> None:
        if isinstance(id_, int):
            with self._abrir() as con:
                con.execute("UPDATE preguntas_pendientes SET resuelta = %s WHERE id = %s", (resuelta, id_))

    def eliminar(self, id_: object) -> None:
        if isinstance(id_, int):
            with self._abrir() as con:
                con.execute("DELETE FROM preguntas_pendientes WHERE id = %s", (id_,))
