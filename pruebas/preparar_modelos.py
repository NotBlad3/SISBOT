"""Descarga, una sola vez, todo lo que el chatbot necesita para correr SIN internet.

- Embeddings (intfloat/multilingual-e5-base) y reranker -> volumen hf_cache
- Modelo de Ollama (OLLAMA_MODELO, por defecto qwen2.5:3b) -> volumen ollama_modelos

Se ejecuta con:  docker compose -f docker-compose.pruebas.yml --profile preparar run --rm preparar
"""
import json
import os
import urllib.request

from sentence_transformers import CrossEncoder, SentenceTransformer

from sisbot import config

print(f"Embeddings: {config.MODELO_EMBEDDINGS}")
SentenceTransformer(config.MODELO_EMBEDDINGS)
print(f"Reranker: {config.RERANKER_MODELO}")
CrossEncoder(config.RERANKER_MODELO)

modelo = os.environ.get("OLLAMA_MODELO", "qwen2.5:3b")
url = os.environ.get("OLLAMA_URL", "http://ollama:11434").rstrip("/")
print(f"Ollama: descargando {modelo} (puede tardar varios minutos)...")
solicitud = urllib.request.Request(
    f"{url}/api/pull", data=json.dumps({"model": modelo, "stream": False}).encode(),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(solicitud, timeout=3600) as r:
    print(json.load(r))
print("Listo. Ya puedes correr las pruebas sin internet.")
