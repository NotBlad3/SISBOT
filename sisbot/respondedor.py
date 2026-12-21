"""Elige quién responde las preguntas según la variable MODO del .env.

    MODO=api       Claude (API de Anthropic) busca y responde. Máxima calidad, tiene costo.
    MODO=local     Todo en tu computadora: buscador + modelo local con Ollama. Gratis.
    MODO=hibrido   Responde en local cuando la búsqueda encuentra evidencia
                   clara; solo si no la encuentra (o el modelo local no sabe
                   responder) se usa la API. Ahorra la mayor parte del costo.
    MODO=busqueda  Solo en la consola: muestra los fragmentos, sin ningún modelo.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import config
from .claude import ClaudeClient
from .local import SIN_INFORMACION, LocalClient
from .respuesta import ConHistorial, RespuestaRAG

if TYPE_CHECKING:
    from .buscador import BuscadorQdrant

MODOS = ("api", "local", "hibrido", "busqueda")


def leer_modo(por_defecto: str = "api") -> str:
    modo = (config.leer("MODO") or por_defecto).strip().lower()
    if modo == "híbrido":
        modo = "hibrido"
    if modo not in MODOS:
        raise RuntimeError(f"MODO={modo!r} no es válido. Usa uno de: {', '.join(MODOS)}.")
    return modo


class HibridoClient(ConHistorial):
    """Local primero; la API solo para las preguntas difíciles."""

    motor = "hibrido"

    def __init__(self, buscador: BuscadorQdrant) -> None:
        self.buscador = buscador
        self.local = LocalClient(buscador)
        self.max_turnos = self.local.max_turnos
        # Confianzas con las que se responde en local (alta | media).
        minima = (config.leer("CONFIANZA_MINIMA_LOCAL", "media") or "media").lower()
        self.confianzas_local = {"alta"} if minima == "alta" else {"alta", "media"}
        try:
            self.claude: ClaudeClient | None = ClaudeClient(buscador=buscador)
        except RuntimeError as e:
            print(f"[!] Modo híbrido sin API ({e}). Todas las preguntas se responderán en local.")
            self.claude = None
        self.historial: list[dict] = []

    @property
    def descripcion(self) -> str:
        api = f"respaldo: {self.claude.modelo}" if self.claude else "sin API de respaldo"
        return f"híbrido — {self.local.descripcion}; {api}"

    def _decidir(self, pregunta: str, historial: list[dict] | None):
        """("lista", respuesta) | ("local", plan) | ("claude", pregunta limpia)."""
        local = self.local
        pregunta, rechazo = local.filtrar(pregunta)
        if rechazo:
            return "lista", rechazo
        local._revisar_disponible()
        if not local.disponible and self.claude:
            return "claude", pregunta
        lista, plan = local.preparar(pregunta, historial)
        if lista:
            # Sin resultados o sin evidencia suficiente: el modelo local no sabe, responde Claude.
            if lista.stop_reason in ("sin_resultados", "sin_evidencia") and self.claude:
                return "claude", pregunta
            return "lista", lista
        if plan.busqueda.confianza not in self.confianzas_local and self.claude:
            return "claude", pregunta
        return "local", plan

    def _sin_respuesta(self, respuesta: RespuestaRAG) -> bool:
        return self.claude is not None and (
            respuesta.motor not in ("local", "directa") or SIN_INFORMACION[:25] in respuesta.texto
        )

    def responder(self, pregunta: str, historial: list[dict] | None = None) -> RespuestaRAG:
        tipo, dato = self._decidir(pregunta, historial)
        if tipo == "lista":
            return dato
        if tipo == "claude":
            return self.claude.responder(dato, historial)
        respuesta = self.local.cerrar(dato, self.local.redactar(dato))
        # Evidencia débil, Ollama caído o el modelo local no supo: responde Claude.
        return self.claude.responder(pregunta, historial) if self._sin_respuesta(respuesta) else respuesta

    def responder_stream(self, pregunta: str, historial: list[dict] | None = None):
        tipo, dato = self._decidir(pregunta, historial)
        if tipo == "lista":
            yield {"tipo": "fin", "respuesta": dato}
            return
        if tipo == "claude":
            yield {"tipo": "estado", "texto": "Consultando con el modelo avanzado…"}
            yield {"tipo": "fin", "respuesta": self.claude.responder(dato, historial)}
            return
        partes: list[str] = []
        yield from self.local.redactar_en_vivo(dato, partes)
        respuesta = self.local.cerrar(dato, "".join(partes).strip() or None)
        if self._sin_respuesta(respuesta):
            yield {"tipo": "reinicio", "texto": "Consultando con el modelo avanzado…"}
            respuesta = self.claude.responder(pregunta, historial)
        yield {"tipo": "fin", "respuesta": respuesta}


class ClaudeConMemoria:
    """Envuelve al cliente de Claude: antes de pagar la API busca si la misma pregunta
    ya se respondió (sisbot/memoria.py) y, después, guarda la respuesta nueva."""

    def __init__(self, claude: ClaudeClient, memoria, local: LocalClient | None = None) -> None:
        self._claude = claude
        self.memoria = memoria
        self._local = local

    def __getattr__(self, nombre):            # modelo, max_turnos, descripcion, conversar...
        return getattr(self._claude, nombre)

    def _se_entiende_sola(self, pregunta: str, historial: list[dict] | None) -> bool:
        if not historial:
            return True
        # Con historial, solo si no es una pregunta de seguimiento ("¿y el ciclo 8?").
        return self._local is not None and self._local.consulta(pregunta, historial) == pregunta

    def responder(self, pregunta: str, historial: list[dict] | None = None) -> RespuestaRAG:
        sola = self._se_entiende_sola(pregunta, historial)
        if sola:
            guardada = self.memoria.obtener(pregunta)
            if guardada:
                print("[memoria] Respuesta de la API reutilizada (sin costo).")
                return guardada
        respuesta = self._claude.responder(pregunta, historial)
        if sola and respuesta.texto.strip() and respuesta.stop_reason in (None, "end_turn"):
            from .pendientes import no_supo

            if not no_supo(respuesta):
                self.memoria.guardar(pregunta, respuesta)
        return respuesta


def activar_memoria(bot, memoria):
    """Pone la memoria de respuestas delante de la API. Devuelve el bot a usar."""
    if isinstance(bot, ClaudeClient):
        return ClaudeConMemoria(bot, memoria)
    if isinstance(bot, HibridoClient) and bot.claude is not None:
        bot.claude = ClaudeConMemoria(bot.claude, memoria, bot.local)
    return bot


def responder_en_vivo(bot, pregunta: str, historial: list[dict] | None = None):
    """Eventos para el servidor: los modos con streaming lo usan; el resto (API)
    entrega la respuesta completa en un único evento "fin"."""
    if hasattr(bot, "responder_stream"):
        yield from bot.responder_stream(pregunta, historial)
    else:
        yield {"tipo": "estado", "texto": "Redactando la respuesta…"}
        yield {"tipo": "fin", "respuesta": bot.responder(pregunta, historial)}


def olvidar_respuestas(bot, solo_local: bool = False) -> None:
    """Vacía la caché: los documentos cambiaron y lo guardado puede estar desactualizado.

    solo_local=True conserva la memoria de la API (se agregó una pregunta frecuente, nada cambió de lo que ya se sabía)."""
    local = getattr(bot, "local", bot)
    if hasattr(local, "cache"):
        local.cache.vaciar()
    claude = bot if isinstance(bot, ClaudeConMemoria) else getattr(bot, "claude", None)
    if isinstance(claude, ClaudeConMemoria) and not solo_local:
        claude.memoria.olvidar()


def crear_respondedor(buscador: BuscadorQdrant, modo: str | None = None):
    """Devuelve un objeto con responder(), conversar(), reiniciar(), max_turnos y descripcion."""
    modo = modo or leer_modo()
    if modo == "api":
        return ClaudeClient(buscador=buscador)
    if modo == "local":
        return LocalClient(buscador)
    if modo == "hibrido":
        return HibridoClient(buscador)
    raise RuntimeError("MODO=busqueda solo está disponible en la consola.")
