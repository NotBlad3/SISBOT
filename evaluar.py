"""Mide la precisión del buscador con preguntas de prueba.

Uso (desde la carpeta chatbot-uns, con Qdrant encendido):
    .\\venv\\Scripts\\python.exe evaluar.py        # resumen
    .\\venv\\Scripts\\python.exe evaluar.py -v     # detalle de cada pregunta

Para cada pregunta se indica qué resultado se espera (parte del chunk_id, el
documento o el nombre de la asignatura). Se mide:
    acierto@1  el primer resultado es el esperado
    acierto@3  el esperado está entre los tres primeros
    precisión  de los resultados que se muestran, cuántos son los esperados
               (los demás son "ruido": cursos parecidos, documentos de otro tema)

Agrega aquí las preguntas reales de los estudiantes que fallen: así cada
cambio en el buscador se puede comprobar con números y no "a ojo".
"""

from __future__ import annotations

import sys

from sisbot.analisis import normalizar

# (pregunta, esperado). esperado: {"chunk": [...]} partes del chunk_id,
# {"documento": [...]} nombre del documento, {"asignatura": [...]} nombre del
# curso. "no_chunk": el primer resultado NO debe ser ese.
PRUEBAS: list[tuple[str, dict]] = [
    # Horarios de un curso concreto (el caso de "Software II" vs cursos parecidos)
    ("horario de ingenieria de software II", {"chunk": ["1411-0047"]}),
    ("horario de ing software 2", {"chunk": ["1411-0047"]}),
    ("a que hora es ingenieria de sofware ii", {"chunk": ["1411-0047"]}),
    ("quien dicta base de datos II", {"chunk": ["1411-0033"]}),
    ("horario de base de datos I", {"chunk": ["1411-0022"]}),
    ("horario de redes de computadoras II", {"chunk": ["1411-0044"]}),
    ("horario de tesis II", {"chunk": ["1411-0064"]}),
    ("horario de inteligencia artificial", {"chunk": ["1411-0045"]}),
    ("horario de aplicaciones distribuidas", {"chunk": ["1411-0031"]}),
    ("sistemas de informacion 2 horario", {"chunk": ["1411-0035"]}),
    ("gestion de tecnologias de informacion II que dias hay clase", {"chunk": ["1411-0046"]}),
    ("en que dias es fisica 1", {"chunk": ["1411-0007"]}),
    ("horario de octavo ciclo", {"chunk": ["_c08_resumen"]}),
    # Malla curricular
    ("cuantos creditos tiene ingenieria de software II", {"asignatura": ["ingenieria de software ii"]}),
    ("prerrequisito de investigacion de operaciones I", {"asignatura": ["investigacion de operaciones i"]}),
    # Costos, calendario, trámites, escuela
    ("cuanto cuesta la matricula", {"chunk": ["episi_info_costo_matricula", "faq_costo_matricula"]}),
    ("cuanto cuesta un curso desaprobado", {"chunk": ["episi_info_costo_desaprobados", "faq_costo_desaprobado"]}),
    ("costo del carne universitario", {"chunk": ["episi_info_costo_otros", "tusne"]}),
    ("cuando inician las clases", {"chunk": ["inicio_clases", "faq_calendario"]}),
    ("como presento un documento por mesa de partes digital", {"chunk": ["mesa_partes_uns_paso", "mesa_partes_uns_definicion", "faq_mesa_partes"]}),
    ("horario de atencion de mesa de partes", {"chunk": ["mesa_partes_uns_horario", "faq_mesa_partes"]}),
    ("donde descargo el FUT", {"chunk": ["episi_info_fut_descarga", "fut_", "faq_fut"]}),
    ("quien es el director de la escuela", {"chunk": ["episi_info_director_contacto", "faq_director"]}),
    ("que laboratorios tiene la escuela", {"chunk": ["episi_info_laboratorios", "faq_laboratorios"]}),
    ("campo laboral del ingeniero de sistemas", {"chunk": ["episi_info_campo_laboral", "faq_campo_laboral"]}),
    # Reglamentos
    ("requisitos para obtener el titulo profesional", {"documento": ["reglamento_gradosytitulos_2022.pdf"]}),
    ("cuantos dias tengo para reclamar una nota", {"documento": ["REGLAMENTO DEL ESTUDIANTE 2024.pdf"]}),
    ("como recupero mi contrasena del siigaa", {"documento": ["Preguntas_frecuentes_SIIGAA_EPISI.pdf"]}),
]


def coincide(resultado: dict, esperado: dict) -> bool:
    chunk = resultado.get("chunk_id", "")
    meta = resultado.get("metadata") or {}
    if any(parte in chunk for parte in esperado.get("chunk", [])):
        return True
    if meta.get("documento") in esperado.get("documento", []):
        return True
    nombres = [normalizar(meta.get(k) or "") for k in ("asignatura", "unidad", "titulo")]
    for buscado in esperado.get("asignatura", []):
        # Nombre exacto al final ("... Ingeniería de Software II"), no "Software I".
        if any(n == buscado or n.endswith(" " + buscado) for n in nombres):
            return True
    return False


def evaluar(buscador, pruebas=PRUEBAS, limite: int = 5, detalle: bool = False) -> dict:
    a1 = a3 = mostrados = buenos = 0
    for pregunta, esperado in pruebas:
        resultados = buscador.buscar_detallado(pregunta, limite=limite).resultados
        if "no_chunk" in esperado:
            ok1 = ok3 = not (resultados and esperado["no_chunk"] in resultados[0]["chunk_id"])
            marcas = []
        else:
            marcas = [coincide(r, esperado) for r in resultados]
            ok1 = bool(marcas[:1]) and marcas[0]
            ok3 = any(marcas[:3])
            mostrados += len(resultados)
            buenos += sum(marcas)
        a1 += ok1
        a3 += ok3
        if detalle or not ok1:
            print(f"{'OK ' if ok1 else ('~3 ' if ok3 else 'MAL')} {pregunta}")
            if detalle or not ok3:
                for r, m in zip(resultados, marcas or [None] * len(resultados)):
                    print(f"      {'*' if m else ' '} {r['relevancia']:.2f} {r['chunk_id']}")
    n = len(pruebas)
    resumen = {
        "acierto@1": a1 / n,
        "acierto@3": a3 / n,
        "precision": buenos / mostrados if mostrados else 0.0,
        "resultados_promedio": mostrados / n,
    }
    print(
        f"\nPreguntas: {n} | acierto@1: {resumen['acierto@1']:.0%} | "
        f"acierto@3: {resumen['acierto@3']:.0%} | precisión de lo mostrado: "
        f"{resumen['precision']:.0%} | resultados por pregunta: {resumen['resultados_promedio']:.1f}"
    )
    return resumen


def main() -> None:
    from sisbot.buscador import BuscadorQdrant

    buscador = BuscadorQdrant()
    try:
        evaluar(buscador, detalle="-v" in sys.argv)
    finally:
        buscador.cerrar()


if __name__ == "__main__":
    main()
