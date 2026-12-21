"""Servidor web de SISBOT.

Sirve el frontend de la carpeta web/ y expone una API JSON:
    POST /api/chat   {"pregunta": str, "historial": [{"pregunta": str, "respuesta": str}, ...]}
                     -> {"texto": str, "fuentes": [...], "busquedas": [...], "motor": str}
    POST /api/chat/stream  mismo cuerpo; responde por partes (NDJSON) mientras
                     el modelo escribe: la web muestra el texto al instante.
    POST /api/entrar   {"usuario", "clave", "admin"?}   inicia sesión (admin: exige esa cuenta)
    POST /api/salir    {}                               cierra la sesión
    POST /api/perfil   {"nombre"}                       cambia el nombre visible
    POST /api/uso      {"visita", "segundos"}           tiempo de uso, para las estadísticas
    GET  /api/sesion -> {"usuario": {...} | null}       quién está dentro
    POST /api/voz      cuerpo = audio grabado (audio/webm) -> {"texto", "segundos", "duracion"}
                       voz a texto con Whisper en esta PC (ver sisbot/voz.py)
    GET  /api/voces  -> {"voces": [{"id", "nombre"}], "por_defecto"}   voces de SISBOT (Piper)
    POST /api/hablar   {"texto", "voz"?, "velocidad"?} -> audio/wav   texto a voz (ver sisbot/lector.py)

Solo para la cuenta de administrador (ver sisbot/documentos.py):
    GET  /api/admin/documentos           lo que sabe SISBOT, por documento
    GET  /api/admin/fragmentos?id=...    texto de un documento
    POST /api/admin/pdf                  cuerpo = el PDF; cabecera X-Nombre. Devuelve la vista previa
    POST /api/admin/aprobar              {"borrador", "titulo", "excluir", "reemplaza"} -> avance (NDJSON)
    POST /api/admin/estado               {"id", "activo"}   activa o desactiva un documento
    POST /api/admin/eliminar             {"id"}             borra un PDF subido
    GET  /api/admin/usuarios             cuentas creadas
    POST /api/admin/usuarios             {"nombre", "usuario", "clave"}   crea una cuenta de estudiante
    GET  /api/admin/estadisticas         uso de SISBOT (ver sisbot/estadisticas.py)
    POST /api/admin/limpiar-frecuentes   {}                 pone en cero las preguntas frecuentes
    POST /api/admin/preguntas            {"id", "accion"}   resolver | reabrir | eliminar una sin respuesta
    POST /api/admin/probar               {"id"}             vuelve a hacer una pregunta sin respuesta
    POST /api/admin/aprender             {"pregunta", "respuesta", "fuentes", "reemplaza"?}  guarda (o edita) una
                                         respuesta del chat como pregunta frecuente (data/chunks/aprendido.jsonl)
    GET  /api/admin/aprendido            lo que aprendió SISBOT: respuestas de la API guardadas y aprobadas
    POST /api/admin/aprendido            {"accion": "borrar_guardada", "clave"} | {"accion": "borrar_aprobada", "id"}

    GET  /api/salud  -> {"ok": true, "modo": str, "descripcion": str, "voz": bool}  (para Docker)

Con DEPURACION=true (solo para pruebas, no en producción):
    /api/chat además devuelve "recuperados" (chunk_id encontrados) y "confianza".
    POST /api/buscar {"pregunta": str, "limite": int} -> resultados del buscador,
                     sin modelo de lenguaje (para medir la recuperación aparte).

El chat exige haber iniciado sesión (cookie "sisbot_sesion"). Las cuentas están
en PostgreSQL (ver sisbot/usuarios.py). EXIGIR_LOGIN=false lo desactiva, solo
para las pruebas automáticas.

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
import sys
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import anthropic
import psycopg

from sisbot import aulas, config
from sisbot.buscador import BuscadorQdrant
from sisbot.documentos import Documentos, ErrorDocumento
from sisbot.estadisticas import Estadisticas
from sisbot.pdf import ErrorPdf
from sisbot.pendientes import Pendientes, no_supo
from sisbot.respondedor import activar_memoria, crear_respondedor, leer_modo, olvidar_respuestas, responder_en_vivo
from sisbot.usuarios import ErrorCuenta, Usuarios
from sisbot.lector import ErrorLector, Lector
from sisbot.memoria import RespuestasGuardadas
from sisbot.voz import ErrorVoz, Transcriptor

MAX_CUERPO = 200_000            # bytes por solicitud
MAX_PDF = 30 * 1024 * 1024
MAX_AUDIO = 8 * 1024 * 1024    # ~1 minuto de voz sobra
MAX_PREGUNTA = 2_000            # caracteres
MAX_RESPUESTA_HISTORIAL = 8_000

# Se crea en main() según MODO (api | local | hibrido). Los clientes y el
# buscador son seguros entre hilos, y responder() no guarda estado, así que
# basta una sola instancia.
BOT = None
BUSCADOR: BuscadorQdrant | None = None
MODO = "api"
DEPURACION = False
CUENTAS: Usuarios | None = None      # None = sin login (EXIGIR_LOGIN=false)
COOKIE_SEGURA = False
DOCUMENTOS: Documentos | None = None
PENDIENTES: Pendientes | None = None  # preguntas sin respuesta; necesita la base de datos
ESTADISTICAS: Estadisticas | None = None
MEMORIA: RespuestasGuardadas | None = None   # respuestas de la API guardadas (necesita la base de datos)
VOZ: Transcriptor | None = None       # None = micrófono desactivado (VOZ=false)
LECTOR: Lector | None = None          # None = sin voz propia (LECTOR=false); la web usa las de Windows

COOKIE = "sisbot_sesion"
INVITADO = {"id": 0, "usuario": "invitado", "nombre": "Invitado", "rol": "estudiante"}
RUTAS_CUENTA = ("/api/entrar", "/api/salir", "/api/perfil")
RUTAS_ADMIN = ("/api/admin/pdf", "/api/admin/aprobar", "/api/admin/estado", "/api/admin/eliminar",
               "/api/admin/preguntas", "/api/admin/probar", "/api/admin/usuarios", "/api/admin/limpiar-frecuentes",
               "/api/admin/aprender", "/api/admin/aprendido")


def _anotar(pregunta: str, historial: list[dict], respuesta) -> None:
    """Guarda lo que necesita el panel Estadísticas, sin anotar quién preguntó."""
    if PENDIENTES and ESTADISTICAS:
        PENDIENTES.anotar(pregunta, historial, respuesta)
        ESTADISTICAS.anotar(pregunta, historial, respuesta)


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


def _cuerpo(respuesta, pregunta: str) -> dict:
    """JSON de una respuesta para el navegador (y datos de diagnóstico en pruebas)."""
    cuerpo = {
        "texto": respuesta.texto,
        "fuentes": respuesta.fuentes,
        "busquedas": respuesta.busquedas,
        "motor": respuesta.motor,
        "aulas": aulas.botones(pregunta),       # botones "Ver camino en 3D"
    }
    if DEPURACION:
        cuerpo["recuperados"] = respuesta.recuperados
        cuerpo["confianza"] = respuesta.confianza
        cuerpo["stop_reason"] = respuesta.stop_reason
    return cuerpo


class Manejador(BaseHTTPRequestHandler):
    server_version = "SISBOT/1.0"

    # -- Respuestas -------------------------------------------------------------
    def _enviar(self, estado: int, cuerpo: bytes, tipo: str, cache: str, cookie: str | None = None) -> None:
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", cache)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, estado: int, datos: dict, cookie: str | None = None) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self._enviar(estado, cuerpo, "application/json; charset=utf-8", "no-store", cookie)

    def _archivo(self, ruta: Path) -> None:
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "image/svg+xml"):
            tipo += "; charset=utf-8"
        self._enviar(200, ruta.read_bytes(), tipo, "no-cache")

    # -- Cuentas y sesión -------------------------------------------------------
    def _token(self) -> str | None:
        try:
            galleta = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return None
        return galleta.value if galleta else None

    def _usuario(self) -> dict | None:
        return CUENTAS.de_sesion(self._token()) if CUENTAS else INVITADO

    @staticmethod
    def _cookie(token: str, segundos: int) -> str:
        return (f"{COOKIE}={token}; Path=/; Max-Age={segundos}; HttpOnly; SameSite=Lax"
                + ("; Secure" if COOKIE_SEGURA else ""))

    def _cuenta(self, datos: dict) -> None:
        if CUENTAS is None:
            self._json(200, {"usuario": INVITADO})
            return
        if self.path == "/api/salir":
            CUENTAS.salir(self._token())
            self._json(200, {"usuario": None}, self._cookie("", 0))
            return
        if self.path == "/api/perfil":
            usuario = self._usuario()
            if not usuario:
                raise ErrorCuenta(401, "Tu sesión terminó. Vuelve a iniciar sesión.")
            self._json(200, {"usuario": CUENTAS.cambiar_nombre(usuario["id"], datos.get("nombre"))})
            return
        usuario, token = CUENTAS.entrar(datos.get("usuario"), datos.get("clave"), self.client_address[0],
                                        solo_admin=datos.get("admin") is True)
        self._json(200, {"usuario": usuario}, self._cookie(token, CUENTAS.dias * 86400))

    # -- Administrador ----------------------------------------------------------
    def _exigir_admin(self) -> None:
        usuario = self._usuario()
        if not usuario:
            raise ErrorCuenta(401, "Tu sesión terminó. Vuelve a iniciar sesión.")
        if usuario["rol"] != "admin":
            raise ErrorCuenta(403, "Solo el administrador puede hacer esto.")

    def _admin(self, accion) -> None:
        """Ejecuta `accion` si quien llama es el administrador y traduce sus errores."""
        try:
            self._exigir_admin()
            accion()
        except (ErrorCuenta, ErrorDocumento) as e:
            self._json(e.estado, {"error": e.mensaje})
        except ErrorPdf as e:
            self._json(422, {"error": str(e)})
        except psycopg.Error as e:
            self._sin_base(e)
        except Exception as e:  # noqa: BLE001
            print(f"[docs] {type(e).__name__}: {e}")
            self._json(500, {"error": "No se pudo completar. Revisa que Docker esté encendido y la consola del servidor."})

    def _recibir_pdf(self) -> None:
        if self.headers.get_content_type() != "application/pdf":
            raise ErrorDocumento(415, "Solo se aceptan archivos PDF.")
        try:
            largo = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            largo = 0
        if largo <= 0 or largo > MAX_PDF:
            raise ErrorDocumento(413, f"El PDF está vacío o pesa más de {MAX_PDF // 1024 // 1024} MB.")
        datos = self.rfile.read(largo)
        nombre = unquote(self.headers.get("X-Nombre", ""))[:200]
        self._json(200, DOCUMENTOS.previsualizar(datos, nombre or "documento.pdf"))

    def _accion_admin(self, datos: dict) -> None:
        if self.path == "/api/admin/aprobar":
            self._aprobar(datos)
            return
        if self.path == "/api/admin/usuarios":
            if CUENTAS is None:
                raise ErrorCuenta(503, "Las cuentas están desactivadas (EXIGIR_LOGIN=false).")
            creado = CUENTAS.registrar(datos.get("nombre"), datos.get("usuario"), datos.get("clave"))
            self._json(200, {"creado": creado, "usuarios": self._lista_usuarios()})
            return
        if self.path == "/api/admin/limpiar-frecuentes":
            if ESTADISTICAS is None:
                raise ErrorCuenta(503, "Las estadísticas necesitan la base de datos.")
            ESTADISTICAS.limpiar_frecuentes()
            self._json(200, {"frecuentes": []})
            return
        if self.path in ("/api/admin/preguntas", "/api/admin/probar"):
            self._preguntas(datos)
            return
        if self.path == "/api/admin/aprender":
            hecho = DOCUMENTOS.aprender(datos.get("pregunta"), datos.get("respuesta"), datos.get("fuentes"),
                                        datos.get("reemplaza"))
            olvidar_respuestas(BOT, solo_local=True)
            self._json(200, {**hecho, **self._datos_aprendido()})
            return
        if self.path == "/api/admin/aprendido":
            accion = datos.get("accion")
            if accion == "borrar_guardada":
                if MEMORIA is None:
                    raise ErrorCuenta(503, "La memoria de respuestas está desactivada.")
                MEMORIA.borrar(datos.get("clave"))
            elif accion == "borrar_aprobada":
                DOCUMENTOS.eliminar_aprendida(datos.get("id"))
                olvidar_respuestas(BOT, solo_local=True)
            else:
                raise ErrorCuenta(400, "Acción no válida.")
            self._json(200, self._datos_aprendido())
            return
        if self.path == "/api/admin/estado":
            DOCUMENTOS.cambiar_estado(datos.get("id"), datos.get("activo") is True)
        else:
            DOCUMENTOS.eliminar(datos.get("id"))
        self._json(200, {"documentos": DOCUMENTOS.listar()})

    @staticmethod
    def _lista_usuarios() -> list[dict]:
        return [{**u, "creado": u["creado"].isoformat(), "ultimo_ingreso": u["ultimo_ingreso"] and u["ultimo_ingreso"].isoformat()}
                for u in (CUENTAS.listar() if CUENTAS else [])]

    @staticmethod
    def _datos_aprendido() -> dict:
        return {
            "guardadas": MEMORIA.listar() if MEMORIA else [],
            "resumen": MEMORIA.resumen() if MEMORIA else {"guardadas": 0, "ahorradas": 0},
            "dias": MEMORIA.dias if MEMORIA else 0,
            "aprobadas": DOCUMENTOS.listar_aprendidas(),
        }

    def _estadisticas(self) -> None:
        if PENDIENTES is None or ESTADISTICAS is None:
            raise ErrorCuenta(503, "Las estadísticas necesitan la base de datos.")
        self._json(200, {"preguntas": PENDIENTES.listar(), **ESTADISTICAS.resumen()})

    def _preguntas(self, datos: dict) -> None:
        """Marca, elimina o vuelve a probar una pregunta que quedó sin respuesta."""
        if PENDIENTES is None:
            raise ErrorCuenta(503, "Las preguntas sin respuesta necesitan la base de datos.")
        id_, accion = datos.get("id"), datos.get("accion")
        if self.path == "/api/admin/probar":
            fila = PENDIENTES.buscar(id_)
            if not fila:
                raise ErrorCuenta(404, "Esa pregunta ya no está en la lista.")
            historial = [{"role": "user", "content": fila["contexto"]},
                         {"role": "assistant", "content": "(respuesta anterior)"}] if fila["contexto"] else []
            try:
                respuesta = aulas.responder(fila["pregunta"], historial) or BOT.responder(fila["pregunta"], historial)
            except Exception as e:  # noqa: BLE001
                raise ErrorCuenta(*_error_api(e)) from None
            self._json(200, {"respuesta": respuesta.texto, "supo": not no_supo(respuesta)})
            return
        if accion == "eliminar":
            PENDIENTES.eliminar(id_)
        elif accion in ("resolver", "reabrir"):
            PENDIENTES.marcar(id_, accion == "resolver")
        else:
            raise ErrorCuenta(400, "Acción no válida.")
        self._json(200, {"preguntas": PENDIENTES.listar()})

    def _aprobar(self, datos: dict) -> None:
        """Avance por partes (NDJSON). Si el navegador se va, la carga termina igual."""
        self._abrir_ndjson()

        def enviar(evento: dict) -> None:
            try:
                self.wfile.write((json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
            except OSError:
                pass

        try:
            hecho = DOCUMENTOS.aprobar(
                datos.get("borrador"), datos.get("titulo"), datos.get("excluir"), datos.get("reemplaza"),
                avisar=lambda n, total: enviar({"tipo": "avance", "hechos": n, "total": total}),
            )
            enviar({"tipo": "fin", **hecho, "documentos": DOCUMENTOS.listar()})
        except ErrorDocumento as e:
            enviar({"tipo": "error", "error": e.mensaje})
        except Exception as e:  # noqa: BLE001
            print(f"[docs] {type(e).__name__}: {e}")
            enviar({"tipo": "error", "error": "No se pudo agregar el documento. Revisa que Docker esté encendido "
                                              "y la consola del servidor."})

    def _sin_base(self, e: Exception) -> None:
        print(f"[BD] {type(e).__name__}: {e}")
        self._json(503, {"error": "La base de datos de usuarios no responde. Revisa que Docker esté encendido."})

    # -- Voz --------------------------------------------------------------------
    def _recibir_voz(self) -> None:
        try:
            if VOZ is None:
                raise ErrorVoz(503, "El micrófono está desactivado en este servidor (VOZ=false).")
            if not self._usuario():
                raise ErrorCuenta(401, "Tu sesión terminó. Vuelve a iniciar sesión.")
            if not self.headers.get_content_type().startswith("audio/"):
                raise ErrorVoz(415, "Se espera un audio.")
            try:
                largo = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                largo = 0
            if largo <= 0 or largo > MAX_AUDIO:
                raise ErrorVoz(413, "El audio está vacío o es demasiado largo.")
            self._json(200, VOZ.transcribir(self.rfile.read(largo)))
        except (ErrorVoz, ErrorCuenta) as e:
            self._json(e.estado, {"error": e.mensaje})
        except psycopg.Error as e:
            self._sin_base(e)

    def _hablar(self, datos: dict) -> None:
        if LECTOR is None:
            raise ErrorLector(503, "La voz de SISBOT está desactivada (LECTOR=false).")
        try:
            audio = LECTOR.hablar(datos.get("texto"), datos.get("voz"), datos.get("velocidad", 1.0))
        except ErrorLector:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[lector] {type(e).__name__}: {e}")
            raise ErrorLector(500, "No se pudo generar la voz. Revisa la consola del servidor.") from None
        self._enviar(200, audio, "audio/wav", "no-store")

    # -- GET: archivos estáticos ------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        ruta_url = self.path.split("?", 1)[0].split("#", 1)[0]
        if ruta_url == "/api/salud":
            self._json(200, {"ok": True, "modo": MODO, "descripcion": BOT.descripcion, "voz": VOZ is not None})
            return
        if ruta_url == "/api/voces":
            self._json(200, LECTOR.listar() if LECTOR else {"voces": [], "por_defecto": None})
            return
        if ruta_url == "/api/sesion":
            try:
                self._json(200, {"usuario": self._usuario()})
            except psycopg.Error as e:
                self._sin_base(e)
            return
        if ruta_url == "/api/admin/documentos":
            self._admin(lambda: self._json(200, {"documentos": DOCUMENTOS.listar()}))
            return
        if ruta_url == "/api/admin/estadisticas":
            self._admin(self._estadisticas)
            return
        if ruta_url == "/api/admin/usuarios":
            self._admin(lambda: self._json(200, {"usuarios": self._lista_usuarios()}))
            return
        if ruta_url == "/api/admin/aprendido":
            self._admin(lambda: self._json(200, self._datos_aprendido()))
            return
        if ruta_url == "/api/admin/fragmentos":
            id_ = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
            self._admin(lambda: self._json(200, DOCUMENTOS.fragmentos(id_)))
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
        if self.path not in ("/api/chat", "/api/chat/stream", "/api/buscar", "/api/uso", "/api/voz", "/api/hablar", *RUTAS_CUENTA, *RUTAS_ADMIN) or (
            self.path == "/api/buscar" and not DEPURACION
        ):
            self._json(404, {"error": "No encontrado."})
            return

        if self.path == "/api/admin/pdf":
            self._admin(self._recibir_pdf)
            return

        if self.path == "/api/voz":
            self._recibir_voz()
            return

        # Exigir JSON impide que un formulario de otra página use la sesión abierta.
        if self.headers.get_content_type() != "application/json":
            self._json(415, {"error": "Se espera JSON."})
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

        try:
            if self.path in RUTAS_CUENTA:
                self._cuenta(datos if isinstance(datos, dict) else {})
                return
            if self.path in RUTAS_ADMIN:
                self._admin(lambda: self._accion_admin(datos if isinstance(datos, dict) else {}))
                return
            if not self._usuario():
                raise ErrorCuenta(401, "Tu sesión terminó. Vuelve a iniciar sesión.")
            if self.path == "/api/uso":
                if ESTADISTICAS and isinstance(datos, dict):
                    ESTADISTICAS.sumar_uso(datos.get("visita"), datos.get("segundos"))
                self._json(200, {"ok": True})
                return
            if self.path == "/api/hablar":
                self._hablar(datos if isinstance(datos, dict) else {})
                return
        except (ErrorCuenta, ErrorLector) as e:
            self._json(e.estado, {"error": e.mensaje})
            return
        except psycopg.Error as e:
            self._sin_base(e)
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
            respuesta = aulas.responder(pregunta, historial) or BOT.responder(pregunta, historial)
        except Exception as e:  # noqa: BLE001
            estado, mensaje = _error_api(e)
            self._json(estado, {"error": mensaje})
            return
        self._json(200, _cuerpo(respuesta, pregunta))
        _anotar(pregunta, historial, respuesta)

    def _abrir_ndjson(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _chat_en_vivo(self, pregunta: str, historial: list[dict]) -> None:
        """Respuesta por partes (NDJSON): una línea JSON por evento.

        {"tipo":"delta","texto":...}   trozo del texto mientras el modelo escribe
        {"tipo":"estado","texto":...}  aviso para mostrar mientras se espera
        {"tipo":"reinicio",...}        se descarta lo mostrado (pasa a otro modelo)
        {"tipo":"fin", ...cuerpo}      respuesta definitiva (igual que /api/chat)
        {"tipo":"error","error":...}   algo falló
        """
        self._abrir_ndjson()

        def enviar(evento: dict) -> None:
            self.wfile.write((json.dumps(evento, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        try:
            lugar = aulas.responder(pregunta, historial)
            if lugar:
                enviar({"tipo": "fin", **_cuerpo(lugar, pregunta)})
                _anotar(pregunta, historial, lugar)
                return
            for evento in responder_en_vivo(BOT, pregunta, historial):
                if evento["tipo"] == "fin":
                    enviar({"tipo": "fin", **_cuerpo(evento["respuesta"], pregunta)})
                    _anotar(pregunta, historial, evento["respuesta"])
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
    global BOT, BUSCADOR, MODO, DEPURACION, CUENTAS, COOKIE_SEGURA, DOCUMENTOS, PENDIENTES, ESTADISTICAS, VOZ, LECTOR, MEMORIA
    host = config.leer("HOST", "127.0.0.1")
    puerto = config.leer_entero("PUERTO", 8000)

    if config.leer_bool("EXIGIR_LOGIN", True):
        CUENTAS = Usuarios()
        COOKIE_SEGURA = config.leer_bool("COOKIE_SEGURA")
        try:
            CUENTAS.preparar()
            PENDIENTES = Pendientes(CUENTAS.abrir)
            PENDIENTES.preparar()
            ESTADISTICAS = Estadisticas(CUENTAS.abrir)
            ESTADISTICAS.preparar()
        except psycopg.OperationalError as e:
            sys.exit(f"[BD] No se pudo conectar con la base de datos de usuarios:\n{e}\n"
                     "Abre Docker Desktop y ejecuta: docker compose up -d")
    else:
        print("[!] EXIGIR_LOGIN=false: cualquiera puede usar el chat sin cuenta.")

    MODO = leer_modo()
    DEPURACION = config.leer_bool("DEPURACION")
    buscador = BUSCADOR = BuscadorQdrant()
    BOT = crear_respondedor(buscador, MODO)
    if CUENTAS is not None:
        memoria = RespuestasGuardadas(CUENTAS.abrir)
        if memoria.activa:
            try:
                memoria.preparar()
                BOT = activar_memoria(BOT, memoria)
                MEMORIA = memoria
                print(f"[memoria] Las respuestas de la API se guardan {memoria.dias} días.")
            except psycopg.Error as e:
                print(f"[memoria] Sin memoria de respuestas: {e}")
    DOCUMENTOS = Documentos(buscador, al_cambiar=lambda: olvidar_respuestas(BOT))
    if config.leer_bool("VOZ", True):
        VOZ = Transcriptor()
        VOZ.precargar()
    if config.leer_bool("LECTOR", True):
        LECTOR = Lector()
        LECTOR.precargar()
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
