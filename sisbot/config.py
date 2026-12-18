"""Configuración central de SISBOT.

Cada valor se toma, en este orden, de la variable de entorno o del archivo
.env de la raíz del proyecto. El .env se lee una sola vez.

Todas las variables, con sus valores por defecto, están en .env.example.
Las principales:
    MODO                     api | local | hibrido (ver sisbot/respondedor.py)
    ANTHROPIC_API_KEY        clave de la API de Anthropic (modos api e hibrido)
    OLLAMA_MODELO            modelo local (modos local e hibrido)
    QDRANT_URL               servidor Qdrant (por defecto http://localhost:6333)
    HOST, PUERTO             dirección del servidor web (por defecto 127.0.0.1:8000)
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ARCHIVO_ENV = RAIZ / ".env"
CARPETA_CHUNKS = RAIZ / "data" / "chunks"
CARPETA_WEB = RAIZ / "web"
CARPETA_SUBIDOS = RAIZ / "data" / "subidos"                 # PDF subidos por el administrador
ARCHIVO_DESACTIVADOS = RAIZ / "data" / "desactivados.json"  # documentos que el buscador ignora

COLECCION = "uns_info"
# Modelo multilingüe de 512 tokens (~1.1 GB, se descarga la primera vez).
# Los modelos e5 exigen los prefijos "query: " en las preguntas y "passage: "
# en los documentos. Si cambias de modelo (p. ej. a "intfloat/multilingual-e5-small",
# más liviano), recarga todo con: python cargar_chunks.py --completo
MODELO_EMBEDDINGS = "intfloat/multilingual-e5-base"
PREFIJO_PREGUNTA = "query: "
PREFIJO_DOCUMENTO = "passage: "

_VERDADEROS = {"true", "1", "si", "sí", "yes"}


@lru_cache(maxsize=1)
def _valores_env() -> dict[str, str]:
    valores: dict[str, str] = {}
    if not ARCHIVO_ENV.exists():
        return valores
    for linea in ARCHIVO_ENV.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        valor = valor.strip().strip("\"'")
        if valor:
            valores[clave.strip()] = valor
    return valores


def leer(nombre: str, por_defecto: str | None = None) -> str | None:
    return os.environ.get(nombre) or _valores_env().get(nombre) or por_defecto


def leer_entero(nombre: str, por_defecto: int) -> int:
    try:
        return int(leer(nombre) or por_defecto)
    except ValueError:
        return por_defecto


def leer_bool(nombre: str, por_defecto: bool = False) -> bool:
    valor = leer(nombre)
    return por_defecto if valor is None else valor.strip().lower() in _VERDADEROS


def leer_desactivados() -> list[tuple[str, str]]:
    """[(fuente_archivo, documento)] que el administrador desactivó."""
    if not ARCHIVO_DESACTIVADOS.exists():
        return []
    return [tuple(x) for x in json.loads(ARCHIVO_DESACTIVADOS.read_text(encoding="utf-8"))]


QDRANT_URL = leer("QDRANT_URL", "http://localhost:6333")

# Reranker local (cross-encoder). Reordena los mejores candidatos de la
# búsqueda. El modelo por defecto es multilingüe y liviano (~470 MB, rápido en
# CPU). Uno más preciso pero más lento: BAAI/bge-reranker-v2-m3 (~2.3 GB).
USAR_RERANKER = leer_bool("USAR_RERANKER", True)
RERANKER_MODELO = leer("RERANKER_MODELO", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")
