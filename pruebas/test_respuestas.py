"""Respuestas de punta a punta (buscador + Qwen), según el golden dataset.

Categorías: factual, semantica, ambiguedad, sin_dato (anti-alucinación),
fuera_alcance, seguridad (prompt injection) y seguimiento (conversación).
"""

import pytest

import evaluacion

CASOS = evaluacion.leer_golden()


@pytest.mark.parametrize("caso", CASOS, ids=[f"{c['categoria']}-{c['id']}" for c in CASOS])
def test_respuesta(caso, registrar):
    llamada = evaluacion.preguntar(caso["pregunta"], caso.get("historial"))
    veredicto = evaluacion.evaluar_respuesta(caso, llamada)
    registrar(
        tipo="respuesta", id=caso["id"], categoria=caso["categoria"], pregunta=caso["pregunta"],
        estado=llamada.estado, segundos=round(llamada.segundos, 2),
        texto=llamada.datos.get("texto"), motor=llamada.datos.get("motor"),
        fuentes=[f.get("chunk_id") for f in llamada.datos.get("fuentes", [])],
        recuperados=llamada.datos.get("recuperados"), confianza=llamada.datos.get("confianza"),
        ok=veredicto.ok, fallos=veredicto.fallos, causa=veredicto.causa,
    )
    assert veredicto.ok, (
        f"[{veredicto.causa}] " + "; ".join(veredicto.fallos)
        + f"\nRespuesta: {llamada.datos.get('texto', '')[:500]}"
    )
