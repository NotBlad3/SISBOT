"""Voz a texto con Whisper (faster-whisper), en tu PC y sin gastar API.

El navegador graba el audio (webm/opus) y lo envía a POST /api/voz; aquí se
convierte en texto. El modelo se carga en segundo plano al encender el
servidor, así la primera pregunta hablada no espera la carga.

Configuración en el .env (opcional):
    VOZ=true                 false desactiva el micrófono
    VOZ_MODELO=small         tiny | base | small | medium (más grande = más preciso y más lento)
    VOZ_DISPOSITIVO=auto     auto: GPU NVIDIA si funciona, si no CPU | cuda | cpu
"""

from __future__ import annotations

import io
import os
import re
import sys
import threading
import time

from sisbot import config

# Palabras de la escuela: ayudan a Whisper a escribirlas bien.
VOCABULARIO = (
    "SISBOT, EPISI, UNS, Universidad Nacional del Santa, Ingeniería de Sistemas e Informática, "
    "TUSNE, FUT, ciclo, primer ciclo, octavo ciclo, créditos, malla curricular, sílabo, matrícula, "
    "Mesa de Partes, laboratorio de redes, aula."
)

# Frases que Whisper inventa a veces cuando solo hay silencio o ruido.
ALUCINACIONES = (
    "amara.org", "subtítulos realizados", "subtitulos realizados", "gracias por ver",
    "suscríbete", "suscribete", "¡gracias por ver el video!",
)


def decodificar(audio: bytes, frecuencia: int = 16000):
    """Audio grabado (webm, ogg, mp4...) -> numpy float32 mono a 16 kHz, como lo espera Whisper.

    Se hace aquí y no con faster_whisper.decode_audio porque esa función usa una
    opción de PyAV (metadata_errors) que las versiones nuevas ya no aceptan.
    """
    import av
    import numpy as np

    trozos = []
    with av.open(io.BytesIO(audio), mode="r") as contenedor:
        remuestreo = av.AudioResampler(format="s16", layout="mono", rate=frecuencia)
        for cuadro in contenedor.decode(audio=0):
            for salida in remuestreo.resample(cuadro):
                trozos.append(salida.to_ndarray().reshape(-1))
        for salida in remuestreo.resample(None):     # vacía lo que quedó pendiente
            trozos.append(salida.to_ndarray().reshape(-1))
    if not trozos:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(trozos).astype(np.float32) / 32768.0


INTERROGATIVAS = re.compile(
    r"^(qu[eé]|qui[eé]n(es)?|c[oó]mo|cu[aá]ndo|d[oó]nde|ad[oó]nde|cu[aá]l(es)?|cu[aá]nt[oa]s?|por qu[eé]|"
    r"para qu[eé]|hay|puedo|tengo|se puede|me (puedes|podr[ií]as))\b",
    re.IGNORECASE,
)


# Palabras que Whisper confunde por cómo suenan; en SISBOT siempre se quiere decir la segunda.
CONFUSIONES = ((re.compile(r"\bsiglo(s)?\b", re.IGNORECASE), "ciclo"),)


def corregir_palabras(texto: str) -> str:
    for patron, correcta in CONFUSIONES:
        texto = patron.sub(lambda m: _mismo_formato(m.group(0), correcta + (m.group(1) or "")), texto)
    return texto


def _mismo_formato(original: str, nueva: str) -> str:
    if original.isupper():
        return nueva.upper()
    return nueva[0].upper() + nueva[1:] if original[0].isupper() else nueva


def arreglar_pregunta(texto: str) -> str:
    """Whisper a veces escribe '¡Qué eres!' en vez de '¿Qué eres?'. Si empieza como pregunta, la deja como pregunta."""
    limpio = texto.strip().strip("¡!¿?.").strip()
    if limpio and INTERROGATIVAS.match(limpio) and "?" not in texto:
        return f"¿{limpio[0].upper()}{limpio[1:]}?"
    return texto


def _usar_dll_de_torch() -> None:
    """En Windows, la GPU necesita cuBLAS y cuDNN: se toman los que ya trae PyTorch."""
    if sys.platform != "win32":
        return
    try:
        import importlib.util

        especificacion = importlib.util.find_spec("torch")
        if especificacion and especificacion.origin:
            carpeta = os.path.join(os.path.dirname(especificacion.origin), "lib")
            if os.path.isdir(carpeta):
                os.add_dll_directory(carpeta)
                os.environ["PATH"] = carpeta + os.pathsep + os.environ.get("PATH", "")
    except Exception:  # noqa: BLE001
        pass


class ErrorVoz(Exception):
    def __init__(self, estado: int, mensaje: str):
        super().__init__(mensaje)
        self.estado, self.mensaje = estado, mensaje


class Transcriptor:
    def __init__(self) -> None:
        self.nombre = config.leer("VOZ_MODELO", "small")
        self.dispositivo = config.leer("VOZ_DISPOSITIVO", "auto")
        self._modelo = None
        self._error: str | None = None
        self._listo = threading.Event()
        self._candado = threading.Lock()

    # -- Carga ------------------------------------------------------------------
    def precargar(self) -> None:
        """Carga el modelo en un hilo aparte (la primera vez lo descarga, ~460 MB para small)."""
        threading.Thread(target=self._cargar, name="carga-whisper", daemon=True).start()

    def _cargar(self) -> None:
        inicio = time.perf_counter()
        try:
            from faster_whisper import WhisperModel

            opciones = {"cuda": ["cuda"], "cpu": ["cpu"]}.get(self.dispositivo, ["cuda", "cpu"])
            for dispositivo in opciones:
                try:
                    if dispositivo == "cuda":
                        _usar_dll_de_torch()
                    modelo = WhisperModel(self.nombre, device=dispositivo,
                                          compute_type="float16" if dispositivo == "cuda" else "int8")
                    # Prueba real: los errores de la GPU aparecen al transcribir, no al cargar.
                    import numpy as np
                    list(modelo.transcribe(np.zeros(16000, dtype=np.float32), language="es")[0])
                except Exception as e:  # noqa: BLE001
                    if dispositivo == opciones[-1]:
                        raise
                    print(f"[voz] La GPU no está disponible para Whisper ({type(e).__name__}: {str(e)[:120]}); uso la CPU.")
                    continue
                self._modelo, self.dispositivo = modelo, dispositivo
                break
            nombre_disp = "GPU" if self.dispositivo == "cuda" else "CPU"
            print(f"[voz] Whisper '{self.nombre}' listo en {nombre_disp} ({time.perf_counter() - inicio:.1f} s).")
        except ImportError:
            self._error = "Falta instalar faster-whisper (pip install -r requirements.txt)."
            print(f"[voz] {self._error}")
        except Exception as e:  # noqa: BLE001
            self._error = "No se pudo cargar el modelo de voz. Revisa la consola del servidor."
            print(f"[voz] No se pudo cargar Whisper: {type(e).__name__}: {e}")
        finally:
            self._listo.set()

    @staticmethod
    def _guardar_fallido(audio: bytes) -> None:
        """Deja el último audio que falló y el error en data/voz_fallido.* para revisarlo."""
        import traceback

        try:
            carpeta = config.RAIZ / "data"
            (carpeta / "voz_fallido.webm").write_bytes(audio)
            (carpeta / "voz_fallido.txt").write_text(traceback.format_exc(), encoding="utf-8")
            print("[voz] Audio guardado en data/voz_fallido.webm (error en data/voz_fallido.txt).")
        except OSError:
            pass

    # -- Transcripción ----------------------------------------------------------
    def transcribir(self, audio: bytes) -> dict:
        if not self._listo.wait(timeout=120):
            raise ErrorVoz(503, "El reconocimiento de voz todavía se está preparando. Inténtalo en un momento.")
        if self._modelo is None:
            raise ErrorVoz(503, self._error or "El reconocimiento de voz no está disponible.")

        inicio = time.perf_counter()
        try:
            with self._candado:
                muestras = decodificar(audio)
                if len(muestras) < 1600:              # menos de 0,1 s: no hay nada que transcribir
                    return {"texto": "", "segundos": 0, "duracion": 0}
                segmentos, info = self._modelo.transcribe(
                    muestras,
                    language="es",
                    beam_size=1,
                    vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 500},
                    initial_prompt=VOCABULARIO,
                    condition_on_previous_text=False,
                )
                texto = " ".join(s.text.strip() for s in segmentos).strip()
        except Exception as e:  # noqa: BLE001
            print(f"[voz] {type(e).__name__}: {e}")
            self._guardar_fallido(audio)
            raise ErrorVoz(422, "No se pudo leer el audio. Vuelve a intentarlo.") from None

        if any(frase in texto.lower() for frase in ALUCINACIONES):
            texto = ""
        texto = arreglar_pregunta(corregir_palabras(texto))
        segundos = time.perf_counter() - inicio
        print(f"[voz] Audio de {info.duration:.1f} s transcrito en {segundos:.2f} s: {texto[:80]!r}")
        return {"texto": texto, "segundos": round(segundos, 2), "duracion": round(info.duration, 1)}
