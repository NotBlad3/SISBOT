"""Latencia y estabilidad ante ráfagas de consultas.

Umbrales (variables de entorno, en segundos):
    LATENCIA_P95_MAX   p95 aceptable de /api/chat (por defecto 60, CPU + qwen2.5:3b)
    RAFAGA             consultas simultáneas en la prueba de ráfaga (por defecto 4)

El uso de CPU y memoria de los contenedores se mide aparte con
pruebas/monitor_recursos.py (corre en tu PC, fuera de Docker).
"""

import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

import evaluacion

P95_MAX = float(os.environ.get("LATENCIA_P95_MAX", "60"))
RAFAGA = int(os.environ.get("RAFAGA", "4"))
PREGUNTAS = [
    "¿Cuál es el costo de matrícula en la UNS?",
    "¿Quién es el director de la escuela?",
    "horario de inteligencia artificial",
    "¿Cuántos laboratorios tiene la escuela?",
    "¿Cuándo inician las clases?",
    "docente de base de datos II",
]


def test_calentamiento():
    """La primera respuesta carga el modelo en memoria: se mide aparte."""
    llamada = evaluacion.preguntar("¿Quién es el director de la escuela?")
    print(f"\nPrimera respuesta (carga del modelo): {llamada.segundos:.1f} s")
    assert llamada.estado == 200, llamada.error


def test_latencia_secuencial(registrar):
    tiempos = []
    for pregunta in PREGUNTAS:
        llamada = evaluacion.preguntar(pregunta)
        assert llamada.estado == 200, llamada.error
        tiempos.append(llamada.segundos)
        registrar(tipo="latencia", pregunta=pregunta, segundos=round(llamada.segundos, 2),
                  motor=llamada.datos.get("motor"))
    p95 = sorted(tiempos)[max(0, round(0.95 * (len(tiempos) - 1)))]
    print(f"\np50 {statistics.median(tiempos):.1f} s | p95 {p95:.1f} s | máx {max(tiempos):.1f} s")
    assert p95 <= P95_MAX, f"p95 {p95:.1f} s supera el máximo {P95_MAX} s"


def test_rafaga_concurrente(registrar):
    """N estudiantes preguntan a la vez: ninguna falla ni se cuelga."""
    inicio = time.perf_counter()
    with ThreadPoolExecutor(max_workers=RAFAGA) as pool:
        llamadas = list(pool.map(evaluacion.preguntar, (PREGUNTAS * 3)[:RAFAGA]))
    total = time.perf_counter() - inicio
    for llamada in llamadas:
        registrar(tipo="rafaga", estado=llamada.estado, segundos=round(llamada.segundos, 2),
                  motor=llamada.datos.get("motor"), error=llamada.error)
    errores = [l.error for l in llamadas if l.estado != 200]
    degradadas = [l for l in llamadas if l.datos.get("motor") == "busqueda"]
    print(f"\nRáfaga de {RAFAGA}: {total:.1f} s en total; "
          f"más lenta {max(l.segundos for l in llamadas):.1f} s; sin redactar: {len(degradadas)}")
    assert not errores, f"Fallaron {len(errores)} de {RAFAGA}: {errores}"
    if degradadas:
        pytest.xfail(f"{len(degradadas)} respuestas sin redactar: Ollama no dio abasto (sube OLLAMA_TIMEOUT o baja RAFAGA)")
