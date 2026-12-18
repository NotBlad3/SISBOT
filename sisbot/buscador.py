"""Búsqueda híbrida de SISBOT sobre la colección Qdrant `uns_info`.

1. Semántica: similitud coseno con intfloat/multilingual-e5-base.
2. Por palabras: BM25 sobre el texto y los metadatos de cada chunk.
3. Fusión de ambos rankings (Reciprocal Rank Fusion) y ajustes según la
   pregunta: ciclo, código de asignatura, artículo, servicio del TUSNE, año e
   intención (costos -> TUSNE, horarios, malla curricular, calendario, ...).
4. Si la pregunta nombra una asignatura ("ing software 2"), se priorizan los
   chunks de ESA asignatura y se castigan los de cursos parecidos
   ("Ingeniería de Software I", "Arquitectura de Software").
5. Reranker (opcional, local): un cross-encoder vuelve a leer la pregunta junto
   con los mejores candidatos y los reordena con más precisión.
6. Se descartan los resultados muy por debajo del mejor, en vez de mostrarlos
   "por si acaso".
7. Los chunks de un mismo artículo o sección se unen en un solo resultado.
8. Se generan avisos cuando la pregunta es ambigua o la evidencia es débil.

Al iniciar se leen de Qdrant todos los payloads y vectores (unos 1 700 chunks,
~5 MB). Así cada búsqueda se resuelve en memoria con un producto matricial,
sin pedir a Qdrant la colección completa en cada pregunta. La colección se
modifica con cargar_chunks.py o, desde la web, con sisbot/documentos.py.
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client.models import PointIdsList, PointStruct
from sentence_transformers import SentenceTransformer

from . import config
from .analisis import (
    INTENCIONES, Analisis, analizar, clave_curso, nombre_presentable, numero_ciclo, tokenizar,
)
from .config import COLECCION, MODELO_EMBEDDINGS, PREFIJO_DOCUMENTO, PREFIJO_PREGUNTA, QDRANT_URL
from .horarios import indice_docentes

ARCHIVO_HORARIO = "horario.jsonl"
ARCHIVO_MALLA = "mallacurricular.jsonl"

# Claves del payload que no son metadatos del documento.
CLAVES_NO_METADATA = {"texto", "chunk_id", "fuente_archivo"}

# Parámetros de la búsqueda (ajustados con preguntas de prueba).
RRF_K = 30                  # suavizado de la fusión de rankings
PESO_SINONIMO = 0.5         # peso BM25 de los sinónimos agregados
BM25_K1, BM25_B = 1.2, 0.75
MAX_CARACTERES_RESULTADO = 2500
PALABRAS_CHUNK_CORTO = 12
AJUSTE = {
    "intencion": 1.5,       # documento coincide con la intención de la pregunta
    "ciclo_ok": 1.6,        # el chunk es del ciclo preguntado
    "ciclo_otro": 0.25,     # el chunk es de OTRO ciclo
    "codigo": 3.0,          # código de asignatura exacto
    "articulo": 2.5,        # número de artículo exacto
    "servicio": 3.0,        # número de servicio del TUSNE exacto
    "anio": 1.4,            # año mencionado en la pregunta
    "curriculo_reciente": 1.15,  # sin año explícito, se prefiere el currículo más nuevo
    "chunk_corto": 0.6,     # encabezados sueltos con poco contenido
    "curso_ok": 4.0,        # el chunk es de la asignatura nombrada en la pregunta
    "curso_otro": 0.3,      # el chunk es de OTRA asignatura (p. ej. Software I vs II)
    "resumen_ciclo": 0.5,   # lista de cursos del ciclo, si se preguntó por uno solo
}
# Corte de resultados: se descartan los que quedan muy por debajo del mejor.
RELEVANCIA_MINIMA = 0.45          # sin reranker (fusión de rankings)
RELEVANCIA_MINIMA_RERANK = 0.25   # con reranker
PROBABILIDAD_MINIMA_RERANK = 0.05  # el reranker cree que no responde la pregunta
# El reranker corre en CPU si torch no tiene CUDA: menos candidatos y textos más
# cortos lo hacen ~2 veces más rápido sin perder precisión apreciable.
CANDIDATOS_RERANK = config.leer_entero("CANDIDATOS_RERANK", 12)
MAX_CARACTERES_RERANK = 1000
_RE_ASIGNATURA_UNIDAD = re.compile(r"^Asignatura\s+\S+\s+(.+)$")


@dataclass
class Busqueda:
    resultados: list[dict]
    analisis: Analisis
    avisos: list[str] = field(default_factory=list)
    confianza: str = "baja"   # alta | media | baja


@dataclass
class _Rasgos:
    """Datos de un chunk que se usan en los ajustes, calculados una sola vez."""
    archivo: str
    documento: str | None
    ciclo: int | None
    codigos: set[str]
    articulo: str
    servicio: str
    anio: object
    corto: bool
    curso: str | None = None   # clave_curso() de la asignatura del chunk
    resumen: bool = False      # resumen de horario de un ciclo


def _base_chunk(chunk_id: str) -> str:
    """'reglamento_s0122_c02' -> 'reglamento_s0122' (agrupa partes de un artículo)."""
    return re.sub(r"_c\d+$", "", chunk_id)


def _orden_chunk(chunk_id: str) -> int:
    m = re.search(r"_c(\d+)$", chunk_id)
    return int(m.group(1)) if m else 0


def _nombre_curso(payload: dict) -> str | None:
    """Nombre de la asignatura de un chunk de horario o de malla, si tiene."""
    if payload.get("tipo_seccion") == "horario_asignatura":
        return payload.get("titulo") or None
    if payload.get("asignatura"):
        return str(payload["asignatura"])
    m = _RE_ASIGNATURA_UNIDAD.match(str(payload.get("unidad") or ""))
    return m.group(1) if m else None


def _sigmoide(x: float) -> float:
    return 1 / (1 + math.exp(-x))


class BuscadorQdrant:
    """Genera embeddings de preguntas y recupera chunks de la colección.

    Es seguro usarlo desde varios hilos (el servidor web atiende preguntas en
    paralelo): las búsquedas se serializan con un candado.
    """

    def __init__(self) -> None:
        self.client = QdrantClient(url=QDRANT_URL)
        if not self.client.collection_exists(COLECCION):
            self.client.close()
            raise RuntimeError(
                f"No existe la colección '{COLECCION}' en {QDRANT_URL}. "
                "¿Está Qdrant encendido (docker compose up -d) y cargaste los chunks?"
            )

        print("Cargando modelo de embeddings...")
        self.model = SentenceTransformer(MODELO_EMBEDDINGS)
        self.model.max_seq_length = 512
        self._lock = threading.Lock()
        self.reranker = self._iniciar_reranker()
        self._cargar_corpus()
        self._calentar()

    def _calentar(self) -> None:
        """Una búsqueda de prueba al iniciar: la primera de verdad ya no paga la carga (~5 s)."""
        try:
            self.buscar_detallado("horario de clases", limite=1)
        except Exception as e:  # noqa: BLE001
            print(f"[!] Calentamiento del buscador falló: {e}")

    @staticmethod
    def _iniciar_reranker():
        """Carga el cross-encoder si está activado. Si falla, se sigue sin él."""
        if not config.USAR_RERANKER:
            return None
        try:
            from sentence_transformers import CrossEncoder

            import torch

            donde = "GPU" if torch.cuda.is_available() else "CPU"
            print(f"Cargando reranker {config.RERANKER_MODELO} ({donde})...")
            return CrossEncoder(config.RERANKER_MODELO, max_length=512)
        except Exception as e:  # noqa: BLE001 - sin red, sin memoria, etc.
            print(f"[!] No se pudo cargar el reranker ({type(e).__name__}: {e}). "
                  "Se busca sin él. Para desactivarlo: USAR_RERANKER=false")
            return None

    # -- Cambios desde la web (sisbot/documentos.py) -------------------------------
    def vectorizar(self, textos: list[str], avisar, lote: int = 8) -> list[list[float]]:
        """Vectores de los documentos. Suelta el candado entre lotes: el chat sigue respondiendo."""
        vectores: list[list[float]] = []
        for i in range(0, len(textos), lote):
            with self._lock:
                parte = self.model.encode([PREFIJO_DOCUMENTO + t for t in textos[i:i + lote]],
                                          batch_size=lote, normalize_embeddings=True, show_progress_bar=False)
            vectores.extend(v.tolist() for v in parte)
            avisar(len(vectores), len(textos))
        return vectores

    def agregar(self, ids: list[str], vectores: list[list[float]], payloads: list[dict]) -> None:
        puntos = [PointStruct(id=i, vector=v, payload=p) for i, v, p in zip(ids, vectores, payloads)]
        for i in range(0, len(puntos), 256):
            self.client.upsert(collection_name=COLECCION, points=puntos[i:i + 256], wait=True)

    def quitar(self, ids: list[str]) -> None:
        self.client.delete(collection_name=COLECCION, points_selector=PointIdsList(points=ids), wait=True)

    def recargar(self) -> None:
        with self._lock:
            self._cargar_corpus()

    # -- Corpus en memoria -------------------------------------------------------
    def _cargar_corpus(self) -> None:
        desactivados = set(config.leer_desactivados())
        docs: list[dict] = []
        inactivos: list[dict] = []
        vectores: list[list[float]] = []
        offset = None
        while True:
            puntos, offset = self.client.scroll(
                collection_name=COLECCION, limit=512, offset=offset,
                with_payload=True, with_vectors=True,
            )
            for p in puntos:
                payload = p.payload or {}
                if payload.get("texto") and p.vector is not None:
                    doc = {"id": str(p.id), "payload": payload}
                    archivo = str(payload.get("fuente_archivo") or "")
                    if (archivo, str(payload.get("documento") or archivo)) in desactivados:
                        inactivos.append(doc)
                        continue
                    docs.append(doc)
                    vectores.append(p.vector)
            if offset is None:
                break

        self.docs, self.inactivos = docs, inactivos
        self.n_docs = len(self.docs)
        self.docentes = indice_docentes(self.docs)   # nombre -> cursos que dicta
        matriz = np.asarray(vectores, dtype=np.float32).reshape(self.n_docs, -1)
        normas = np.linalg.norm(matriz, axis=1, keepdims=True)
        self.vectores = matriz / np.maximum(normas, 1e-12)

        self.chunk_ids: list[str] = []
        self.por_base: dict[str, list[int]] = defaultdict(list)
        self.tf: list[Counter] = []
        self.largos: list[int] = []
        self.invertido: dict[str, list[int]] = defaultdict(list)
        self.rasgos: list[_Rasgos] = []
        self.cursos: dict[str, str] = {}   # clave -> nombre para mostrar

        for i, d in enumerate(self.docs):
            p = d["payload"]
            meta = " ".join(
                str(v) for k, v in p.items()
                if k not in CLAVES_NO_METADATA and isinstance(v, (str, int))
            )
            tokens = tokenizar(p["texto"] + " " + meta)
            conteo = Counter(tokens)
            self.tf.append(conteo)
            self.largos.append(len(tokens))
            for t in conteo:
                self.invertido[t].append(i)

            chunk_id = str(p.get("chunk_id", d["id"]))
            self.chunk_ids.append(chunk_id)
            self.por_base[_base_chunk(chunk_id)].append(i)
            self.rasgos.append(_Rasgos(
                archivo=str(p.get("fuente_archivo") or ""),
                documento=p.get("documento"),
                ciclo=numero_ciclo(p.get("ciclo")),
                codigos={str(p.get("codigo") or ""), str(p.get("codigo_asignatura") or "")} - {""},
                articulo=str(p.get("articulo") or ""),
                servicio=str(p.get("numero_servicio") or ""),
                anio=p.get("anio"),
                corto=len(p["texto"].split()) < PALABRAS_CHUNK_CORTO,
                curso=self._registrar_curso(p),
                resumen=p.get("tipo_seccion") == "resumen_ciclo",
            ))

        for indices in self.por_base.values():
            indices.sort(key=lambda i: _orden_chunk(self.chunk_ids[i]))

        self.largo_medio = (sum(self.largos) / self.n_docs) if self.n_docs else 1.0
        self.ciclos_horario = sorted({
            r.ciclo for r in self.rasgos if r.archivo == ARCHIVO_HORARIO and r.ciclo
        })
        self.anio_curriculo = max(
            (r.anio or 0 for r in self.rasgos if r.archivo == ARCHIVO_MALLA),
            default=None,
        )

    def _registrar_curso(self, payload: dict) -> str | None:
        nombre = _nombre_curso(payload)
        if not nombre:
            return None
        clave = clave_curso(nombre)
        if not clave:
            return None
        # Para mostrar se prefiere el nombre con mayúsculas y minúsculas (malla).
        actual = self.cursos.get(clave)
        if actual is None or (actual.isupper() and not nombre.isupper()):
            self.cursos[clave] = nombre
        return clave

    # -- Puntajes ---------------------------------------------------------------
    def _bm25(self, analisis: Analisis) -> dict[int, float]:
        pesos: dict[str, float] = {}
        for t in analisis.terminos_expandidos:
            pesos.setdefault(t, 1.0 if t in analisis.terminos else PESO_SINONIMO)

        puntajes: dict[int, float] = defaultdict(float)
        for termino, peso in pesos.items():
            docs = self.invertido.get(termino)
            if not docs:
                continue
            idf = math.log(1 + (self.n_docs - len(docs) + 0.5) / (len(docs) + 0.5))
            for i in docs:
                f = self.tf[i][termino]
                norma = BM25_K1 * (1 - BM25_B + BM25_B * self.largos[i] / self.largo_medio)
                puntajes[i] += peso * idf * f * (BM25_K1 + 1) / (f + norma)
        return puntajes

    def _densos(self, pregunta: str) -> np.ndarray:
        """Similitud coseno de la pregunta con cada chunk (vectores normalizados)."""
        vector = self.model.encode(PREFIJO_PREGUNTA + pregunta, normalize_embeddings=True)
        return self.vectores @ np.asarray(vector, dtype=np.float32)

    def _ajuste(self, i: int, a: Analisis, archivos: set[str], documentos: set[str]) -> float:
        r = self.rasgos[i]
        factor = 1.0

        if r.archivo in archivos or r.documento in documentos:
            factor *= AJUSTE["intencion"]

        if a.ciclo and r.ciclo:
            factor *= AJUSTE["ciclo_ok"] if r.ciclo == a.ciclo else AJUSTE["ciclo_otro"]

        if a.codigos:
            texto = self.docs[i]["payload"]["texto"]
            if r.codigos & set(a.codigos) or any(c in texto for c in a.codigos):
                factor *= AJUSTE["codigo"]

        if a.articulo and not r.articulo.lower().startswith("servicio") \
                and re.search(rf"\b{a.articulo}\b", r.articulo):
            factor *= AJUSTE["articulo"]
        if a.servicio and (r.servicio == a.servicio
                           or re.search(rf"\bservicio\s+{a.servicio}\b", r.articulo.lower())):
            factor *= AJUSTE["servicio"]

        if a.anios and r.anio in a.anios:
            factor *= AJUSTE["anio"]
        elif not a.anios and r.archivo == ARCHIVO_MALLA and r.anio == self.anio_curriculo:
            factor *= AJUSTE["curriculo_reciente"]

        if a.cursos:
            if r.curso in a.cursos:
                factor *= AJUSTE["curso_ok"]
            elif r.curso:
                factor *= AJUSTE["curso_otro"]
            elif r.resumen:
                factor *= AJUSTE["resumen_ciclo"]

        if r.corto:
            factor *= AJUSTE["chunk_corto"]
        return factor

    def _rerank(self, pregunta: str, indices: list[int]) -> dict[int, float] | None:
        """Probabilidad (0-1) de que cada chunk responda la pregunta."""
        if self.reranker is None or not indices:
            return None
        pares = []
        for i in indices:
            p = self.docs[i]["payload"]
            encabezado = " | ".join(
                str(v) for v in (p.get("documento"), p.get("titulo"), p.get("asignatura"), p.get("unidad"))
                if v
            )
            pares.append((pregunta, f"[{encabezado}]\n{p['texto']}"[:MAX_CARACTERES_RERANK]))
        try:
            puntajes = [float(x) for x in self.reranker.predict(pares, show_progress_bar=False)]
        except Exception as e:  # noqa: BLE001
            print(f"[!] Falló el reranker ({type(e).__name__}: {e}); se usa la fusión.")
            return None
        # Algunos modelos devuelven logits y otros probabilidades.
        if any(x < 0 or x > 1 for x in puntajes):
            puntajes = [_sigmoide(x) for x in puntajes]
        return dict(zip(indices, puntajes))

    # -- API pública --------------------------------------------------------------
    def buscar_detallado(self, pregunta: str, limite: int = 5) -> Busqueda:
        """Busca la pregunta y devuelve resultados, confianza y avisos.

        Cada resultado incluye: texto (con los chunks hermanos del mismo
        artículo), fuente, score (similitud semántica), relevancia (0-1,
        relativa al mejor), chunk_id, metadata y coincidencias (términos de la
        pregunta encontrados en el chunk).
        """
        with self._lock:
            return self._buscar(pregunta, limite)

    def _buscar(self, pregunta: str, limite: int) -> Busqueda:
        a = analizar(pregunta, self.cursos)
        densos = self._densos(pregunta)
        bm25 = self._bm25(a)

        orden_denso = np.argsort(-densos, kind="stable")
        rango_denso = np.empty(self.n_docs, dtype=np.int64)
        rango_denso[orden_denso] = np.arange(1, self.n_docs + 1)
        rango_bm25 = {i: r for r, i in enumerate(sorted(bm25, key=bm25.get, reverse=True), 1)}

        archivos: set[str] = set()
        documentos: set[str] = set()
        # Si preguntan por un costo, mandan los documentos con montos: los
        # reglamentos (matrícula, estudiante, ...) explican el proceso, no el precio.
        intenciones = ["costos"] if "costos" in a.intenciones else a.intenciones
        for nombre in intenciones:
            archivos |= INTENCIONES[nombre].get("archivos", set())
            documentos |= INTENCIONES[nombre].get("documentos", set())

        final: dict[int, float] = {}
        ajustes: dict[int, float] = {}
        for i in range(self.n_docs):
            fusion = 1 / (RRF_K + rango_denso[i])
            if i in rango_bm25:
                fusion += 1 / (RRF_K + rango_bm25[i])
            ajustes[i] = self._ajuste(i, a, archivos, documentos)
            final[i] = float(fusion) * ajustes[i]

        # Un candidato por artículo/sección (sus partes se unen al armar el resultado).
        candidatos, bases_vistas = [], set()
        for i in sorted(final, key=final.get, reverse=True):
            base = _base_chunk(self.chunk_ids[i])
            if base not in bases_vistas:
                bases_vistas.add(base)
                candidatos.append(i)
                if len(candidatos) >= max(CANDIDATOS_RERANK, limite):
                    break

        probabilidades = self._rerank(pregunta, candidatos)
        if probabilidades:
            # El reranker decide el orden; los ajustes (ciclo, curso, código...)
            # se mantienen porque son datos seguros de la pregunta.
            puntaje = {i: probabilidades[i] * ajustes[i] for i in candidatos}
            minima = RELEVANCIA_MINIMA_RERANK
        else:
            puntaje = {i: final[i] for i in candidatos}
            minima = RELEVANCIA_MINIMA
        candidatos.sort(key=puntaje.get, reverse=True)
        mejor = puntaje[candidatos[0]] if candidatos and puntaje[candidatos[0]] > 0 else 1.0

        resultados = []
        for n, i in enumerate(candidatos):
            relevancia = puntaje[i] / mejor
            if n > 0 and relevancia < minima:
                break  # lo que sigue está aún más abajo
            if n > 0 and probabilidades and probabilidades[i] < PROBABILIDAD_MINIMA_RERANK:
                continue
            resultado = self._armar_resultado(
                i, _base_chunk(self.chunk_ids[i]), float(densos[i]), relevancia, a
            )
            if probabilidades:
                resultado["rerank"] = round(probabilidades[i], 3)
            resultados.append(resultado)
            if len(resultados) >= limite:
                break

        confianza = self._confianza(resultados, a)
        return Busqueda(
            resultados=resultados,
            analisis=a,
            avisos=self._avisos(resultados, a, confianza),
            confianza=confianza,
        )

    # -- Auxiliares -----------------------------------------------------------------
    def _armar_resultado(self, i: int, base: str, score: float, relevancia: float, a: Analisis) -> dict:
        p = self.docs[i]["payload"]
        partes = self.por_base.get(base, [i])
        texto = "\n".join(self.docs[j]["payload"]["texto"] for j in partes)
        if len(texto) > MAX_CARACTERES_RESULTADO:
            # Artículo muy largo: solo el chunk encontrado y sus vecinos.
            pos = partes.index(i)
            texto = "\n".join(self.docs[j]["payload"]["texto"] for j in partes[max(0, pos - 1): pos + 2])

        return {
            "texto": texto,
            "fuente": self.rasgos[i].archivo or "desconocido",
            "score": score,
            "relevancia": round(relevancia, 3),
            "chunk_id": str(p.get("chunk_id", "")),
            "metadata": {k: v for k, v in p.items() if k not in CLAVES_NO_METADATA},
            "coincidencias": sorted(set(a.terminos) & set(self.tf[i])),
            "curso": self.rasgos[i].curso,
        }

    @staticmethod
    def _confianza(resultados: list[dict], a: Analisis) -> str:
        if not resultados:
            return "baja"
        top = resultados[0]
        if a.cursos and top.get("curso") in a.cursos and len(a.cursos) == 1:
            return "alta"
        if "rerank" in top:
            if top["rerank"] >= 0.5:
                return "alta"
            if top["rerank"] < PROBABILIDAD_MINIMA_RERANK:
                return "baja"
        if a.codigos or a.articulo or a.servicio:
            meta = top["metadata"]
            exacto = (
                any(c in top["texto"] for c in a.codigos)
                or (a.articulo and re.search(rf"\b{a.articulo}\b", str(meta.get("articulo") or "")))
                or (a.servicio and a.servicio in str(meta.get("numero_servicio") or meta.get("articulo") or ""))
            )
            if exacto:
                return "alta"
        terminos = set(a.terminos)
        if not terminos:
            return "media" if top["score"] >= 0.82 else "baja"
        cobertura = len(set(top["coincidencias"]) & terminos) / len(terminos)
        if cobertura >= 0.6 and top["score"] >= 0.80:
            return "alta"
        if cobertura >= 0.34:
            return "media"
        return "baja"

    def _avisos(self, resultados: list[dict], a: Analisis, confianza: str) -> list[str]:
        avisos = []
        ciclos = ", ".join(map(str, self.ciclos_horario))
        ciclos_encontrados = {
            numero_ciclo(r["metadata"].get("ciclo")) for r in resultados
            if r["fuente"] == ARCHIVO_HORARIO
        }
        if "horario" in a.intenciones and self.ciclos_horario:
            # Solo es ambiguo si los horarios encontrados son de varios ciclos
            # (si se nombró un curso concreto, normalmente salen de uno solo).
            if a.ciclo is None and len(ciclos_encontrados) > 1:
                avisos.append(
                    f"Hay horarios cargados para los ciclos {ciclos}. "
                    "Indica el ciclo para una respuesta precisa."
                )
            elif a.ciclo is not None and a.ciclo not in self.ciclos_horario:
                avisos.append(
                    f"No hay horario cargado para el ciclo {a.ciclo}. "
                    f"Ciclos disponibles: {ciclos}."
                )
        nombres = sorted({nombre_presentable(self.cursos.get(c, c)) for c in a.cursos})
        if len(nombres) > 1:
            avisos.append(
                "La pregunta puede referirse a varias asignaturas: "
                + ", ".join(nombres) + ". Indica cuál (por ejemplo, con su número I o II)."
            )
        anios_malla = {
            r["metadata"].get("anio") for r in resultados if r["fuente"] == ARCHIVO_MALLA
        }
        if len(anios_malla) > 1 and not a.anios:
            avisos.append(
                "Los resultados incluyen más de un currículo ("
                + ", ".join(str(x) for x in sorted(anios_malla))
                + "). Verifica cuál corresponde a tu plan de estudios."
            )
        if confianza == "baja":
            avisos.append(
                "Coincidencia baja: es posible que los documentos no contengan "
                "esta información. Intenta reformular la pregunta."
            )
        return avisos

    def cerrar(self) -> None:
        self.client.close()
