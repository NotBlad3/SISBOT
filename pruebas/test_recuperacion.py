"""Recuperación: ¿el buscador encuentra el fragmento correcto? (sin modelo de lenguaje).

Usa POST /api/buscar, disponible solo con DEPURACION=true. Si esta prueba
falla, el problema está en los datos o en la búsqueda, NO en Qwen: el modelo
no puede responder bien con un fragmento que nunca recibió.
"""

import pytest

import evaluacion

CASOS = [c for c in evaluacion.leer_golden() if c.get("chunks_esperados") and not c.get("historial")]


@pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])
def test_recupera_fragmento_esperado(caso, depuracion, registrar):
    if not depuracion:
        pytest.skip("El servidor no tiene DEPURACION=true (no expone /api/buscar)")
    llamada = evaluacion.buscar(caso["pregunta"], limite=5)
    assert llamada.estado == 200, llamada.error
    ids = [r["chunk_id"] for r in llamada.datos["resultados"]]
    marcas = [evaluacion.coincide_chunk(i, caso["chunks_esperados"]) for i in ids]
    registrar(tipo="recuperacion", id=caso["id"], pregunta=caso["pregunta"], recuperados=ids,
              confianza=llamada.datos.get("confianza"),
              **{"acierto@1": bool(marcas[:1] and marcas[0]), "acierto@3": any(marcas[:3])})
    assert any(marcas[:3]), (
        f"El fragmento esperado {caso['chunks_esperados']} no está entre los 3 primeros: {ids}"
    )
