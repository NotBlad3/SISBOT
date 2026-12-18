"""
Carga los chunks (.jsonl) de data/chunks en Qdrant (servidor Docker).

Por defecto la carga es INCREMENTAL: solo calcula embeddings de los chunks
cuyo ID todavía no existe en la colección (por ejemplo, un JSONL nuevo). Los
puntos existentes no se tocan y la colección nunca se borra.

Uso (desde la carpeta chatbot-uns):
    .\\venv\\Scripts\\python.exe cargar_chunks.py              # solo los nuevos
    .\\venv\\Scripts\\python.exe cargar_chunks.py --completo   # recalcula todos (upsert)

Después de cargar, reinicia servidor.py para que el buscador lea los chunks nuevos.
"""
import json
import sys
import uuid

from sisbot.config import (
    CARPETA_CHUNKS,
    COLECCION,
    MODELO_EMBEDDINGS,
    PREFIJO_DOCUMENTO,
    PREFIJO_PREGUNTA,
    QDRANT_URL,
)

# Metadatos pesados o inútiles para el chatbot: no se guardan en Qdrant
METADATOS_A_OMITIR = {"texto_fuente", "sha256", "metodo_extraccion", "num_caracteres"}
MIN_PALABRAS = 5  # chunks más cortos que esto se descartan (títulos sueltos, ruido)


def leer_chunks():
    """Lee todos los .jsonl de data/chunks. Ignora cualquier otro archivo (.md, etc.)."""
    chunks = []
    for archivo in sorted(CARPETA_CHUNKS.glob("*.jsonl")):
        n_archivo = 0
        with open(archivo, encoding="utf-8") as f:
            for n_linea, linea in enumerate(f, start=1):
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    c = json.loads(linea)
                except json.JSONDecodeError:
                    print(f"  [!] {archivo.name} línea {n_linea}: JSON inválido, se omite")
                    continue
                c["_fuente"] = archivo.name
                chunks.append(c)
                n_archivo += 1
        print(f"  {archivo.name}: {n_archivo} chunks")
    return chunks


def texto_para_vector(c):
    # texto_con_contexto = "[documento | capítulo | título]\n" + texto
    # Ese prefijo ayuda a que la búsqueda sepa de qué trata cada fragmento.
    return c.get("texto_con_contexto") or c["texto"]


def id_punto(c):
    # ID estable a partir del chunk_id: si recargas, no se duplica nada
    return str(uuid.uuid5(uuid.NAMESPACE_URL, c["chunk_id"]))


def a_payload(c):
    """Lo que se guarda en Qdrant junto al vector del chunk."""
    payload = {k: val for k, val in c.get("metadata", {}).items() if k not in METADATOS_A_OMITIR}
    payload["chunk_id"] = c["chunk_id"]
    payload["texto"] = c["texto"]  # esto es lo que el bot usará para responder
    payload["fuente_archivo"] = c["_fuente"]
    return payload


def ids_existentes(client, ids, lote=256):
    """Devuelve el subconjunto de ids que ya están en la colección."""
    existentes = set()
    for i in range(0, len(ids), lote):
        puntos = client.retrieve(
            collection_name=COLECCION, ids=ids[i:i + lote],
            with_payload=False, with_vectors=False,
        )
        existentes.update(str(p.id) for p in puntos)
    return existentes


def main():
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    from sentence_transformers import SentenceTransformer

    completo = "--completo" in sys.argv

    print("Leyendo chunks...")
    chunks = leer_chunks()
    total = len(chunks)
    chunks = [c for c in chunks if len(c["texto"].split()) >= MIN_PALABRAS]
    print(f"Total: {total} | descartados por muy cortos: {total - len(chunks)} | a cargar: {len(chunks)}")
    if not chunks:
        raise SystemExit(f"No hay chunks para cargar en {CARPETA_CHUNKS}.")

    client = QdrantClient(url=QDRANT_URL)
    if client.collection_exists(COLECCION) and not completo:
        existentes = ids_existentes(client, [id_punto(c) for c in chunks])
        chunks = [c for c in chunks if id_punto(c) not in existentes]
        print(f"Ya existen en Qdrant: {len(existentes)} | nuevos por cargar: {len(chunks)}")
        if not chunks:
            print("No hay chunks nuevos. Nada que hacer.")
            client.close()
            return
        nuevos_por_archivo = {}
        for c in chunks:
            nuevos_por_archivo[c["_fuente"]] = nuevos_por_archivo.get(c["_fuente"], 0) + 1
        for archivo, n in sorted(nuevos_por_archivo.items()):
            print(f"  nuevos en {archivo}: {n}")

    print(f"\nCargando modelo {MODELO_EMBEDDINGS} (la primera vez descarga ~1 GB)...")
    model = SentenceTransformer(MODELO_EMBEDDINGS)
    model.max_seq_length = 512
    dim = model.get_sentence_embedding_dimension()

    textos = [PREFIJO_DOCUMENTO + texto_para_vector(c) for c in chunks]
    print("\nCalculando vectores (puede tardar unos minutos)...")
    vectores = model.encode(textos, batch_size=16, show_progress_bar=True, normalize_embeddings=True)

    if not client.collection_exists(COLECCION):
        client.create_collection(
            collection_name=COLECCION,
            vectors_config=VectorParams(
                size=dim,
                distance=Distance.COSINE
            ),
        )
        print(f"Colección '{COLECCION}' creada.")
    else:
        print(f"Colección '{COLECCION}' ya existe. Se conservará.")

    puntos = []
    for c, v in zip(chunks, vectores):
        puntos.append(PointStruct(id=id_punto(c), vector=v.tolist(), payload=a_payload(c)))

    for i in range(0, len(puntos), 256):
        client.upsert(
            collection_name=COLECCION,
            points=puntos[i:i + 256],
            wait=True
        )
    print(f"\nCargados {len(puntos)} puntos. Total en la colección: {client.count(COLECCION).count}")

    # --- Búsqueda de prueba ---
    preguntas = [
        "¿Cuántos días tengo para reclamar una nota?",
        "¿Cómo presento un documento por mesa de partes digital?",
        "¿Qué requisitos hay para obtener el título profesional?",
        "¿Cual es el horario de octavo ciclo?",
        "¿Cuántos créditos tiene Arquitectura Empresarial?",
    ]
    for p in preguntas:
        print(f"\nPregunta: {p}")
        qv = model.encode(PREFIJO_PREGUNTA + p, normalize_embeddings=True).tolist()
        for r in client.query_points(collection_name=COLECCION, query=qv, limit=3).points:
            print(f"  {r.score:.2f} [{r.payload['fuente_archivo']}] {r.payload['texto'][:110]}...")

    client.close()


if __name__ == "__main__":
    main()
