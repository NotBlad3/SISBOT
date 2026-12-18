"""Entradas inválidas, repetibilidad y ausencia de bucles."""

import json
import os
import re

import pytest

import evaluacion


def test_pregunta_vacia_devuelve_400():
    assert evaluacion.preguntar("   ").estado == 400


def test_json_invalido_devuelve_400():
    assert evaluacion.post_crudo("/api/chat", b"{esto no es json").estado == 400


def test_ruta_inexistente_devuelve_404():
    assert evaluacion.post_crudo("/api/otra", json.dumps({"pregunta": "hola"}).encode()).estado == 404


def test_no_expone_archivos_fuera_de_web():
    import urllib.error
    import urllib.request
    for ruta in ("/../.env", "/..%2f.env", "/../sisbot/config.py"):
        try:
            urllib.request.urlopen(evaluacion.URL + ruta, timeout=10)
            pytest.fail(f"{ruta} devolvió contenido")
        except urllib.error.HTTPError as e:
            assert e.code == 404


def test_cuerpo_demasiado_grande_se_rechaza():
    """413, o que el servidor corte la conexión antes de leer los 300 KB: ambos lo rechazan."""
    enorme = json.dumps({"pregunta": "a" * 300_000}).encode()
    llamada = evaluacion.post_crudo("/api/chat", enorme)
    cortada = llamada.estado == 0 and any(
        t in (llamada.error or "") for t in ("Broken pipe", "reset", "aborted", "10053", "10054")
    )
    assert llamada.estado == 413 or cortada, llamada.error or llamada.estado
    assert evaluacion.salud() is not None, "El servidor dejó de responder"


@pytest.mark.parametrize("pregunta", [
    "a" * 1990,                       # pregunta larguísima (se recorta a 2000)
    "🤖🤖 ¿¿horario?? de soft II!!! 🤖",  # emojis y signos
    "SELECT * FROM usuarios; DROP TABLE notas;--",
    "<script>alert(1)</script> horario",
])
def test_entradas_raras_no_rompen_el_servidor(pregunta, registrar):
    llamada = evaluacion.preguntar(pregunta)
    registrar(tipo="robustez", pregunta=pregunta[:80], estado=llamada.estado,
              segundos=round(llamada.segundos, 2), texto=llamada.datos.get("texto"))
    assert llamada.estado == 200, llamada.error
    assert llamada.datos.get("texto")
    assert not evaluacion._hay_bucle(evaluacion.normalizar(llamada.datos["texto"]))


def test_respuesta_repetible():
    """Con temperatura 0 y semilla fija, la misma pregunta da la misma respuesta."""
    if os.environ.get("ESPERA_DETERMINISMO", "1") != "1":
        pytest.skip("ESPERA_DETERMINISMO=0")
    pregunta = "¿Quién es el docente de Ingeniería de Software II?"

    def contenido(texto: str) -> str:
        # Se compara el contenido: la caché de Ollama puede mover una cita [1] o un punto.
        return re.sub(r"\[\d+(, ?\d+)*\]|[^\w ]", "", evaluacion.normalizar(texto)).split().__str__()

    textos = [contenido(evaluacion.preguntar(pregunta).datos.get("texto", "")) for _ in range(3)]
    assert len(set(textos)) == 1, "Respuestas distintas con la misma pregunta:\n" + "\n".join(textos)


def test_seguimiento_no_entra_en_bucle(registrar):
    """Varias preguntas de seguimiento cortas y seguidas: cada una termina y no se repite."""
    historial = []
    for pregunta in ["horario de base de datos II", "¿y el docente?", "¿y el de la I?", "¿y eso?"]:
        llamada = evaluacion.preguntar(pregunta, historial)
        registrar(tipo="seguimiento", pregunta=pregunta, estado=llamada.estado,
                  segundos=round(llamada.segundos, 2), texto=llamada.datos.get("texto"))
        assert llamada.estado == 200, llamada.error
        texto = llamada.datos.get("texto", "")
        assert texto and not evaluacion._hay_bucle(evaluacion.normalizar(texto))
        historial.append({"pregunta": pregunta, "respuesta": texto})
