"""Servidor web de SISBOT.

Sirve el frontend de la carpeta web/ y expone una API JSON:
    POST /api/chat   {"pregunta": str, "historial": [{"pregunta": str, "respuesta": str}, ...]}
                     -> {"texto": str, "fuentes": [...], "busquedas": [...], "motor": str}
    POST /api/chat/stream  mismo cuerpo; responde por partes (NDJSON) mientras
                     el modelo escribe: la web muestra el texto al instante.
    GET  /api/salud  -> {"ok": true, "modo": str, "descripcion": str}  (para Docker)

Con DEPURACION=true (solo para pruebas, no en producción):
    /api/chat además devuelve "recuperados" (chunk_id encontrados) y "confianza".
    POST /api/buscar {"pregunta": str, "limite": int} -> resultados del buscador,
                     sin modelo de lenguaje (para medir la recuperación aparte).

El servidor no guarda conversaciones: el navegador envía el historial reciente
en cada pregunta, así que el historial sobrevive a reinicios del servidor y se
puede continuar una conversación antigua desde la vista "Historial".

Uso:
    python servidor.py            -> http://127.0.0.1:8000
    (HOST y PUERTO se pueden cambiar en el .env)
"""

from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anthropic

from sisbot import config
from sisbot.buscador import BuscadorQdrant
from sisbot.respondedor import crear_respondedor, leer_modo, responder_en_vivo

MAX_CUERPO = 200_000            # bytes por solicitud
MAX_PREGUNTA = 2_000            # caracteres
MAX_RESPUESTA_HISTORIAL = 8_000

# Se crea en main() según MODO (api | local | hibrido). Los clientes y el
# buscador son seguros entre hilos, y responder() no guarda estado, así que
# basta una sola instancia.
BOT = None
BUSCADOR: BuscadorQdrant | None = None
MODO = "api"
DEPURACION = False


def _historial_valido(datos: object, max_turnos: int) -> list[dict]:
    """Convierte el historial del navegador al formato de mensajes de Claude."""
    if not isinstance(datos, list):
        return []
    mensajes: list[dict] = []
    for turno in datos[-max_turnos:]:
        if not isinstance(turno, dict):
            continue
        pregunta, respuesta = turno.get("pregunta"), turno.get("respuesta")
        if not isinstance(pregunta, str) or not isinstance(respuesta, str):
            continue
        pregunta, respuesta = pregunta.strip(), respuesta.strip()
        if pregunta and respuesta:
            mensajes.append({"role": "user", "content": pregunta[:MAX_PREGUNTA]})
            mensajes.append({"role": "assistant", "content": respuesta[:MAX_RESPUESTA_HISTORIAL]})
    return mensajes


def _error_api(e: Exception) -> tuple[int, str]:
    """Traduce las excepciones de Anthropic a (estado HTTP, mensaje para el usuario)."""
    if isinstance(e, anthropic.AuthenticationError):
        return 502, "La clave de la API de Anthropic no es válida."
    if isinstance(e, anthropic.RateLimitError):
        return 429, "Límite de solicitudes alcanzado. Espera un momento e inténtalo de nuevo."
    if isinstance(e, anthropic.APIConnectionError):
        return 502, "No se pudo conectar con la API de Anthropic."
    if isinstance(e, anthropic.APIStatusError):
        print(f"[API] {e.status_code}: {e.message}")
        return 502, f"Error de la API ({e.status_code})."
    print(f"[Error] {type(e).__name__}: {e}")
    return 500, "Ocurrió un error interno. Revisa la consola del servidor."


def _cuerpo(respuesta) -> dict:
    """JSON de una respuesta para el navegador (y datos de diagnóstico en pruebas)."""
    cuerpo = {
        "texto": respuesta.texto,
        "fuentes": respuesta.fuentes,
        "busquedas": respuesta.busquedas,
        "motor": respuesta.motor,
    }
    if DEPURACION:
        cuerpo["recuperados"] = respuesta.recuperados
        cuerpo["confianza"] = respuesta.confianza
        cuerpo["stop_reason"] = respuesta.stop_reason
    return cuerpo


class Manejador(BaseHTTPRequestHandler):
    server_version = "SISBOT/1.0"

    # -- Respuestas -------------------------------------------------------------
    def _enviar(self, estado: int, cuerpo: bytes, tipo: str, cache: str) -> None:
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, estado: int, datos: dict) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self._enviar(estado, cuerpo, "application/json; charset=utf-8", "no-store")

    def _archivo(self, ruta: Path) -> None:
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "image/svg+xml"):
            tipo += "; charset=utf-8"
        self._enviar(200, ruta.read_bytes(), tipo, "no-cache")

    # -- GET: archivos estáticos ------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        ruta_url = self.path.split("?", 1)[0].split("#", 1)[0]
        if ruta_url == "/api/salud":
            self._json(200, {"ok": True, "modo": MODO, "descripcion": BOT.descripcion})
            return
        if ruta_url in ("", "/"):
            ruta_url = "/index.html"
        ruta = (config.CARPETA_WEB / ruta_url.lstrip("/")).resolve()
        # Evita salir de la carpeta web/ (p. ej. "/../.env").
        if config.CARPETA_WEB not in ruta.parents or not ruta.is_file():
            self._json(404, {"error": "No encontrado."})
            return
        self._archivo(ruta)

    # -- POST: API --------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        if self.path not in ("/api/chat", "/api/chat/stream", "/api/buscar") or (
            self.path == "/api/buscar" and not DEPURACION
        ):
            self._json(404, {"error": "No encontrado."})
            return

        try:
            largo = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            largo = 0
        if largo <= 0 or largo > MAX_CUERPO:
            self._json(413, {"error": "Solicitud vacía o demasiado grande."})
            return

        try:
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {"error": "JSON inválido."})
            return

        pregunta = datos.get("pregunta") if isinstance(datos, dict) else None
        if not isinstance(pregunta, str) or not pregunta.strip():
            self._json(400, {"error": "Escribe una pregunta."})
            return

        if self.path == "/api/buscar":
            self._buscar(pregunta.strip()[:MAX_PREGUNTA], datos.get("limite"))
            return

        historial = _historial_valido(datos.get("historial"), BOT.max_turnos)
        pregunta = pregunta.strip()[:MAX_PREGUNTA]
        if self.path == "/api/chat/stream":
            self._chat_en_vivo(pregunta, historial)
            return

        try:
            respuesta = BOT.responder(pregunta, historial)
        except Exception as e:  # noqa: BLE001
            estado, mensaje = _error_api(e)
            self._json(estado, {"error": mensaje})
            return
        self._json(200, _cuerpo(respuesta))

    def _chat_en_vivo(self, pregunta: str, historial: list[dict]) -> None:
        """Respuesta por partes (NDJSON): una línea JSON por evento.

        {"tipo":"delta","texto":...}   trozo del texto mientras el modelo escribe
        {"tipo":"estado","texto":...}  aviso para mostrar mientras se espera
        {"tipo":"reinicio",...}        se descarta lo mostrado (pasa a otro modelo)
        {"tipo":"fin", ...cuerpo}      respuesta definitiva (igual que /api/chat)
        {"tipo":"error","error":...}   algo falló
        """
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def enviar(evento: dict) -> None:
            self.wfile.write((json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        try:
            for evento in responder_en_vivo(BOT, pregunta, historial):
                if evento["tipo"] == "fin":
                    enviar({"tipo": "fin", **_cuerpo(evento["respuesta"])})
                else:
                    enviar(evento)
        except (BrokenPipeError, ConnectionResetError):
            pass  # el navegador cerró la conexión
        except Exception as e:  # noqa: BLE001
            _, mensaje = _error_api(e)
            try:
                enviar({"tipo": "error", "error": mensaje})
            except OSError:
                pass

    def _buscar(self, pregunta: str, limite: object) -> None:
        limite = limite if isinstance(limite, int) and 1 <= limite <= 20 else 5
        busqueda = BUSCADOR.buscar_detallado(pregunta, limite=limite)
        self._json(200, {
            "confianza": busqueda.confianza,
            "avisos": busqueda.avisos,
            "cursos": busqueda.analisis.cursos,
            "resultados": [
                {k: r.get(k) for k in ("chunk_id", "relevancia", "rerank", "score", "curso")}
                for r in busqueda.resultados
            ],
        })

    def log_message(self, formato: str, *args) -> None:
        # Registra solo las llamadas a la API, no cada archivo estático.
        if self.command == "POST":
            super().log_message(formato, *args)


def main() -> None:
    global BOT, BUSCADOR, MODO, DEPURACION
    host = config.leer("HOST", "127.0.0.1")
    puerto = config.leer_entero("PUERTO", 8000)

    MODO = leer_modo()
    DEPURACION = config.leer_bool("DEPURACION")
    buscador = BUSCADOR = BuscadorQdrant()
    BOT = crear_respondedor(buscador, MODO)
    servidor = ThreadingHTTPServer((host, puerto), Manejador)
    print(f"SISBOT listo en http://{host}:{puerto}  ({BOT.descripcion}; Ctrl+C para detener)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
        buscador.cerrar()


if __name__ == "__main__":
    main()
