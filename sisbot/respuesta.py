"""Respuesta común de todos los modos y el historial de la consola."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RespuestaRAG:
    texto: str
    fuentes: list[dict] = field(default_factory=list)
    """Cada fuente: {source, title, vigencia, vigencia_pendiente, chunk_id}."""
    busquedas: list[str] = field(default_factory=list)
    stop_reason: str | None = None
    motor: str = "api"
    """Quién respondió: "api" (Claude), "local" (Ollama), "directa" o "busqueda" (fragmento)."""
    recuperados: list[str] = field(default_factory=list)
    """chunk_id que encontró el buscador (para pruebas y diagnóstico)."""
    confianza: str | None = None
    """Confianza de la búsqueda: alta | media | baja (modo local)."""


class ConHistorial:
    """conversar() y reiniciar() para la consola: guarda los últimos turnos.

    Requiere que la clase defina responder(pregunta, historial), max_turnos y
    self.historial = []. El servidor web no lo usa: el navegador envía el
    historial en cada pregunta.
    """

    max_turnos: int
    historial: list[dict]

    def reiniciar(self) -> None:
        self.historial.clear()

    def conversar(self, pregunta: str) -> RespuestaRAG:
        respuesta = self.responder(pregunta, self.historial)  # type: ignore[attr-defined]
        if respuesta.stop_reason != "refusal":
            # Solo pares (pregunta, texto final): recortar los antiguos es seguro.
            self.historial += [
                {"role": "user", "content": pregunta},
                {"role": "assistant", "content": respuesta.texto},
            ]
            del self.historial[:-2 * self.max_turnos]
        return respuesta
