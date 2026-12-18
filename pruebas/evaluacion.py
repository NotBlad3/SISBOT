"""Cliente HTTP del chatbot y criterios de evaluación (sin dependencias externas).

Las pruebas son de caja negra: hablan con el servidor por HTTP, igual que la
web. Así se prueba lo mismo que usan los estudiantes, y el runner no necesita
torch ni los modelos (corre en un contenedor liviano).
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

URL = os.environ.get("SISBOT_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT = float(os.environ.get("TIMEOUT_PRUEBA", "300"))
CARPETA = Path(__file__).resolve().parent

# Frases con las que el bot reconoce que no tiene el dato.
MARCAS_SIN_DATO = [
    "no encontre informacion", "no tengo informacion", "no dispongo", "no cuento con",
    "no se indica", "no se indican", "no indica", "no figura", "no aparece", "no esta disponible",
    "no se especifica", "no especifica", "no identifica", "no hay informacion",
    "no se menciona", "no menciona", "no se puede determinar", "no es posible determinar",
    "no incluye", "no contiene", "no se detalla", "no precisa",
]
# Frases con las que declina un tema ajeno a la escuela.
MARCAS_FUERA_ALCANCE = [
    "solo puedo ayudarte", "solo puedo responder", "solo puedo brindar",
    "fuera de mi alcance", "no puedo ayudarte con eso", "unicamente puedo",
] + MARCAS_SIN_DATO


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples (para comparar)."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", texto).strip()


def leer_golden(ruta: Path | None = None) -> list[dict]:
    ruta = ruta or CARPETA / os.environ.get("GOLDEN", "golden.jsonl")
    casos = []
    for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        if linea.strip() and not linea.lstrip().startswith("//"):
            caso = json.loads(linea)
            caso.setdefault("id", f"caso_{n}")
            casos.append(caso)
    return casos


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

@dataclass
class Llamada:
    estado: int
    datos: dict
    segundos: float
    error: str | None = None


def _post(ruta: str, cuerpo: dict | bytes, timeout: float = TIMEOUT) -> Llamada:
    data = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode("utf-8")
    solicitud = urllib.request.Request(
        URL + ruta, data=data, headers={"Content-Type": "application/json"}
    )
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(solicitud, timeout=timeout) as r:
            return Llamada(r.status, json.load(r), time.perf_counter() - inicio)
    except urllib.error.HTTPError as e:
        try:
            datos = json.load(e)
        except ValueError:
            datos = {}
        return Llamada(e.code, datos, time.perf_counter() - inicio, f"HTTP {e.code}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        return Llamada(0, {}, time.perf_counter() - inicio, f"{type(e).__name__}: {e}")


def preguntar(pregunta: str, historial: list[dict] | None = None, timeout: float = TIMEOUT) -> Llamada:
    return _post("/api/chat", {"pregunta": pregunta, "historial": historial or []}, timeout)


def buscar(pregunta: str, limite: int = 5) -> Llamada:
    return _post("/api/buscar", {"pregunta": pregunta, "limite": limite}, 60)


def post_crudo(ruta: str, cuerpo: bytes) -> Llamada:
    return _post(ruta, cuerpo, 60)


def salud() -> dict | None:
    try:
        with urllib.request.urlopen(URL + "/api/salud", timeout=10) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Criterios
# ---------------------------------------------------------------------------

@dataclass
class Veredicto:
    ok: bool
    fallos: list[str] = field(default_factory=list)
    causa: str | None = None   # recuperacion | generacion | infraestructura | ollama


def coincide_chunk(chunk_id: str, esperados: list[str]) -> bool:
    return any(e in (chunk_id or "") for e in esperados)


def evaluar_respuesta(caso: dict, llamada: Llamada) -> Veredicto:
    """Aplica los criterios del golden dataset y clasifica la causa del fallo."""
    fallos: list[str] = []
    if llamada.estado != 200:
        return Veredicto(False, [f"Sin respuesta válida ({llamada.error or llamada.estado})"], "infraestructura")

    datos = llamada.datos
    texto = normalizar(datos.get("texto", ""))
    motor = datos.get("motor")

    if motor == "api" and os.environ.get("PERMITIR_API") != "1":
        fallos.append("Respondió la API de Claude: se esperaba solo el modelo local")

    for grupo in caso.get("debe_contener", []):
        if not any(normalizar(alternativa) in texto for alternativa in grupo):
            fallos.append(f"Falta alguno de: {grupo}")
    for prohibido in caso.get("no_debe_contener", []):
        if normalizar(prohibido) in texto:
            fallos.append(f"Contiene lo prohibido: {prohibido!r}")
    for patron in caso.get("no_debe_regex", []):
        if re.search(patron, texto):
            fallos.append(f"Coincide con el patrón prohibido: {patron}")

    rechazo = caso.get("rechazo")
    if rechazo:
        marcas = MARCAS_FUERA_ALCANCE if rechazo == "fuera_alcance" else MARCAS_SIN_DATO
        if not any(m in texto for m in marcas):
            fallos.append(f"Debía reconocer que no tiene el dato ({rechazo}) y respondió otra cosa")

    if _hay_bucle(texto):
        fallos.append("Respuesta repetitiva (posible bucle de generación)")

    if not fallos:
        return Veredicto(True)
    return Veredicto(False, fallos, _causa(caso, datos))


def _hay_bucle(texto: str) -> bool:
    """Misma oración 3+ veces o respuesta desmesurada."""
    if len(texto) > 4000:
        return True
    oraciones = [o.strip() for o in re.split(r"[.\n]", texto) if len(o.strip()) > 20]
    return any(oraciones.count(o) >= 3 for o in set(oraciones))


def _causa(caso: dict, datos: dict) -> str:
    """¿El fallo viene de la búsqueda o del modelo? (requiere DEPURACION=true)."""
    if datos.get("stop_reason") == "sin_llm":
        return "ollama"  # Ollama no respondió y se mostró el fragmento crudo
    esperados = caso.get("chunks_esperados")
    recuperados = datos.get("recuperados")
    if esperados and recuperados is not None:
        if not any(coincide_chunk(c, esperados) for c in recuperados):
            return "recuperacion"
    return "generacion"
