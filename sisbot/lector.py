"""Texto a voz con Piper: la voz propia de SISBOT, en tu PC y sin internet.

Cada voz es un modelo pequeño (~60-110 MB) que se descarga la primera vez desde
Hugging Face (rhasspy/piper-voices) y queda en la caché. La voz por defecto se
carga en segundo plano al encender el servidor; las demás, la primera vez que se eligen.

Configuración en el .env (opcional):
    LECTOR=true                     false apaga la voz de SISBOT (el navegador usa las voces de Windows)
    LECTOR_VOZ=es_MX-claude-high    voz por defecto (ver VOCES)
"""

from __future__ import annotations

import io
import threading
import time
import wave

from sisbot import config

# id -> nombre que se muestra. El id sigue el formato de Piper: idioma_REGIÓN-nombre-calidad.
VOCES = {
    "es_MX-claude-high": "Claude · México",
    "es_MX-ald-medium": "Ald · México",
    "es_AR-daniela-high": "Daniela · Argentina",
    "es_ES-davefx-medium": "Davefx · España",
    "es_ES-sharvard-medium": "Sharvard · España",
}
MAX_TEXTO = 700          # caracteres por pedido (la web envía la respuesta por partes)


class ErrorLector(Exception):
    def __init__(self, estado: int, mensaje: str):
        super().__init__(mensaje)
        self.estado, self.mensaje = estado, mensaje


def _importar_piper():
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:          # versiones anteriores se llamaban "piper"
        from piper import PiperVoice, SynthesisConfig
    return PiperVoice, SynthesisConfig


class Lector:
    def __init__(self) -> None:
        voz = config.leer("LECTOR_VOZ", "es_MX-claude-high")
        self.por_defecto = voz if voz in VOCES else "es_MX-claude-high"
        self._voces: dict[str, object] = {}
        self._errores: dict[str, str] = {}
        self._candado_carga = threading.Lock()
        self._candado_uso = threading.Lock()

    def listar(self) -> dict:
        return {"voces": [{"id": k, "nombre": v} for k, v in VOCES.items()], "por_defecto": self.por_defecto}

    def precargar(self) -> None:
        threading.Thread(target=self._intentar, args=(self.por_defecto,), name="carga-piper", daemon=True).start()

    def _intentar(self, id_: str) -> None:
        try:
            self._voz(id_)
        except ErrorLector as e:
            print(f"[lector] {e.mensaje}")

    # -- Carga de una voz ------------------------------------------------------
    def _voz(self, id_: str):
        if id_ in self._voces:
            return self._voces[id_]
        with self._candado_carga:
            if id_ in self._voces:
                return self._voces[id_]
            inicio = time.perf_counter()
            try:
                PiperVoice, _ = _importar_piper()
            except ImportError:
                raise ErrorLector(503, "Falta instalar piper-tts (pip install -r requirements.txt).") from None
            try:
                modelo, ajustes = self._descargar(id_)
                voz = PiperVoice.load(modelo, config_path=ajustes)
            except Exception as e:  # noqa: BLE001
                print(f"[lector] No se pudo preparar la voz {id_}: {type(e).__name__}: {e}")
                raise ErrorLector(503, f"No se pudo preparar la voz {VOCES[id_]}. Revisa la consola del servidor.") from None
            self._voces[id_] = voz
            print(f"[lector] Voz '{VOCES[id_]}' lista ({time.perf_counter() - inicio:.1f} s).")
            return voz

    @staticmethod
    def _descargar(id_: str) -> tuple[str, str]:
        """Baja el .onnx y su .onnx.json desde Hugging Face (o los toma de la caché)."""
        from huggingface_hub import hf_hub_download

        idioma_region, nombre, calidad = id_.split("-", 2)
        ruta = f"{idioma_region.split('_')[0]}/{idioma_region}/{nombre}/{calidad}/{id_}"
        modelo = hf_hub_download("rhasspy/piper-voices", f"{ruta}.onnx")
        ajustes = hf_hub_download("rhasspy/piper-voices", f"{ruta}.onnx.json")
        return modelo, ajustes

    # -- Síntesis --------------------------------------------------------------
    def hablar(self, texto: object, voz: object = None, velocidad: object = 1.0) -> bytes:
        """Devuelve un WAV con `texto` leído por la voz elegida."""
        if not isinstance(texto, str) or not texto.strip():
            raise ErrorLector(400, "No hay texto para leer.")
        texto = texto.strip()[:MAX_TEXTO]
        id_ = voz if isinstance(voz, str) and voz in VOCES else self.por_defecto
        try:
            velocidad = min(1.5, max(0.7, float(velocidad)))
        except (TypeError, ValueError):
            velocidad = 1.0

        modelo = self._voz(id_)
        _, SynthesisConfig = _importar_piper()
        ajustes = SynthesisConfig(length_scale=1.0 / velocidad)

        inicio = time.perf_counter()
        salida = io.BytesIO()
        with self._candado_uso:
            with wave.open(salida, "wb") as wav:
                formato_puesto = False
                for trozo in modelo.synthesize(texto, syn_config=ajustes):
                    if not formato_puesto:
                        wav.setframerate(trozo.sample_rate)
                        wav.setsampwidth(trozo.sample_width)
                        wav.setnchannels(trozo.sample_channels)
                        formato_puesto = True
                    wav.writeframes(trozo.audio_int16_bytes)
                if not formato_puesto:            # texto sin nada pronunciable
                    wav.setframerate(22050)
                    wav.setsampwidth(2)
                    wav.setnchannels(1)
        datos = salida.getvalue()
        print(f"[lector] {len(texto)} caracteres en {time.perf_counter() - inicio:.2f} s ({VOCES[id_]}).")
        return datos
