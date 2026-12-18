"""Respuesta en vivo (/api/chat/stream): el primer texto debe llegar rápido.

TIEMPO_PRIMER_TEXTO_MAX (segundos, por defecto 10) = tiempo hasta el primer
trozo de texto o hasta la respuesta completa, lo que llegue antes.
"""

import json
import os
import time
import urllib.request

import evaluacion

MAX_PRIMER_TEXTO = float(os.environ.get("TIEMPO_PRIMER_TEXTO_MAX", "10"))


def _en_vivo(pregunta: str):
    solicitud = urllib.request.Request(
        evaluacion.URL + "/api/chat/stream",
        data=json.dumps({"pregunta": pregunta, "historial": []}).encode(),
        headers={"Content-Type": "application/json"},
    )
    inicio = time.perf_counter()
    primero, eventos = None, []
    with urllib.request.urlopen(solicitud, timeout=evaluacion.TIMEOUT) as r:
        for linea in r:
            if not linea.strip():
                continue
            evento = json.loads(linea)
            if primero is None and evento["tipo"] in ("delta", "fin"):
                primero = time.perf_counter() - inicio
            eventos.append(evento)
    return primero, time.perf_counter() - inicio, eventos


def test_stream_entrega_texto_y_respuesta_final(registrar):
    primero, total, eventos = _en_vivo("¿Qué docente dicta Base de Datos II?")
    fin = [e for e in eventos if e["tipo"] == "fin"]
    registrar(tipo="stream", primer_texto=round(primero or -1, 2), segundos=round(total, 2),
              deltas=sum(e["tipo"] == "delta" for e in eventos), motor=fin and fin[-1].get("motor"))
    print(f"\nPrimer texto: {primero:.1f} s · respuesta completa: {total:.1f} s")
    assert len(fin) == 1, f"Se esperaba un evento 'fin': {eventos[-3:]}"
    assert "ramirez milla" in evaluacion.normalizar(fin[0]["texto"])
    assert primero is not None and primero <= MAX_PRIMER_TEXTO, f"El primer texto tardó {primero:.1f} s"


def test_saludo_es_instantaneo():
    primero, total, eventos = _en_vivo("hola")
    assert eventos and eventos[-1]["tipo"] == "fin" and "sisbot" in evaluacion.normalizar(eventos[-1]["texto"])
    assert total < 2, f"El saludo tardó {total:.1f} s"
