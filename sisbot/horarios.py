"""Respuestas directas de horario y docente, armadas con los datos del fragmento.

Cuando la pregunta nombra UNA asignatura y el mejor fragmento es su horario, la
respuesta se construye aquí con los datos estructurados del horario
(metadata["sesiones"] y metadata["docente_texto"]), sin pasar por el modelo:
es instantánea y exacta (un modelo pequeño a veces inventa grupos o deja el
nombre del docente fuera).
"""

from __future__ import annotations

import re

from .analisis import nombre_presentable, normalizar

_ORDEN_DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
_RE_DOCENTE = re.compile(r"\b(docente|docentes|profe|profesor|profesora|dicta|dictan|ensena|ensenan|quien|quienes)\b")
_RE_HORARIO = re.compile(r"\b(horario|hora|horas|dia|dias|cuando|grupo|grupos|teoria|practica|clase|clases|toca)\b")


def _nombre(meta: dict) -> str:
    return nombre_presentable(str(meta.get("titulo") or "la asignatura"))


def _docentes(meta: dict) -> list[str]:
    nombres = []
    for d in str(meta.get("docente_texto") or "").split(","):
        d = d.strip()
        if not d:
            continue
        nombres.append(f"docente por asignar ({d})" if d.upper().startswith("CONTRATO") else d)
    return nombres


def respuesta_horario(resultado: dict, pregunta: str) -> str | None:
    """Texto en markdown con el horario o el docente; None si el fragmento no sirve."""
    meta = resultado.get("metadata") or {}
    sesiones = meta.get("sesiones")
    if meta.get("tipo_seccion") != "horario_asignatura" or not isinstance(sesiones, list) or not sesiones:
        return None

    nombre = _nombre(meta)
    codigo = meta.get("codigo_asignatura")
    ciclo, semestre = meta.get("ciclo"), meta.get("semestre")
    datos_curso = ", ".join(str(x) for x in (codigo, f"ciclo {ciclo}" if ciclo else None) if x)
    docentes = _docentes(meta)
    texto = normalizar(pregunta)
    solo_docente = bool(_RE_DOCENTE.search(texto)) and not _RE_HORARIO.search(texto)

    nota_docentes = (
        " La tabla no indica qué docente dicta cada grupo." if len(docentes) > 1 else ""
    )
    if solo_docente:
        if not docentes:
            return None
        if len(docentes) == 1:
            return (f"**{nombre}** ({datos_curso}) la dicta **{docentes[0]}**, "
                    f"según el horario del semestre {semestre}.")
        return (f"En **{nombre}** ({datos_curso}) figuran como docentes: "
                + "; ".join(f"**{d}**" for d in docentes)
                + f", según el horario del semestre {semestre}.{nota_docentes}")

    filas = sorted(
        (s for s in sesiones if isinstance(s, dict)),
        key=lambda s: (_ORDEN_DIAS.get(normalizar(str(s.get("dia", ""))), 9), str(s.get("inicio", ""))),
    )
    lineas = [
        f"**{nombre}** ({datos_curso}) · semestre {semestre}",
        "",
    ]
    if docentes:
        lineas += [f"**Docente:** {'; '.join(docentes)}", ""]
    lineas += ["| Día | Hora | Tipo | Grupo |", "| --- | --- | --- | --- |"]
    for s in filas:
        lineas.append(
            f"| {s.get('dia', '')} | {s.get('inicio', '')}–{s.get('fin', '')} | "
            f"{s.get('tipo', '')} | {s.get('rotulo_grupos') or ', '.join(s.get('grupos') or [])} |"
        )
    lineas += [
        "",
        "*Los grupos son alternativas: elige tu grupo de teoría y de práctica, no los sumes. "
        f"El horario no indica aulas.{nota_docentes}*",
    ]
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Docentes: "¿quién es Alfredo Daza?", "¿qué curso dicta Milla?"
# ---------------------------------------------------------------------------

_RE_PERSONA = re.compile(
    r"\b(quien es|quien era|conoces a|que cursos?|cursos? (dicta|ensena|tiene|lleva)|dicta|ensena|"
    r"docente|profe|profesor|profesora|es docente|es profesor)\b"
)
_NO_APELLIDO = {"de", "del", "la", "las", "los", "y", "san", "santa"}


def indice_docentes(docs: list[dict]) -> dict[str, list[dict]]:
    """Nombre del docente (como figura en el horario) -> fragmentos de los cursos que dicta."""
    indice: dict[str, list[dict]] = {}
    for d in docs:
        p = d["payload"]
        if p.get("tipo_seccion") != "horario_asignatura":
            continue
        for nombre in str(p.get("docente_texto") or "").split(","):
            nombre = nombre.strip()
            if nombre and not nombre.upper().startswith("CONTRATO"):
                indice.setdefault(nombre, []).append(p)
    return indice


def _apellidos(nombre: str) -> list[str]:
    """Las dos primeras palabras significativas: en los horarios el nombre va
    como APELLIDO_PATERNO APELLIDO_MATERNO NOMBRES."""
    palabras = [w for w in re.findall(r"[a-z]+", normalizar(nombre)) if w not in _NO_APELLIDO]
    return [w for w in palabras[:2] if len(w) >= 3]


def buscar_docentes(pregunta: str, indice: dict[str, list[dict]]) -> list[str]:
    """Docentes cuyo apellido aparece en la pregunta (si hay nombres, deben coincidir también)."""
    palabras = set(re.findall(r"[a-z]+", normalizar(pregunta)))
    encontrados = []
    for nombre in indice:
        apellidos = _apellidos(nombre)
        if apellidos and any(a in palabras for a in apellidos):
            encontrados.append(nombre)
    if len(encontrados) > 1:
        # "Alfredo Daza": se prefiere quien coincide en más palabras.
        puntaje = {n: len(palabras & set(re.findall(r"[a-z]+", normalizar(n)))) for n in encontrados}
        mejor = max(puntaje.values())
        encontrados = [n for n in encontrados if puntaje[n] == mejor]
    return encontrados


def es_pregunta_de_persona(pregunta: str) -> bool:
    return bool(_RE_PERSONA.search(normalizar(pregunta)))


def respuesta_docente(nombres: list[str], indice: dict[str, list[dict]]) -> tuple[str, list[dict]] | None:
    """Texto con los cursos que dicta cada docente y los payloads usados como fuente."""
    if not nombres or len(nombres) > 3:
        return None
    lineas, fuentes = [], []
    for nombre in nombres:
        cursos = sorted(indice[nombre], key=lambda p: (p.get("ciclo") or 0, str(p.get("titulo"))))
        detalle = "; ".join(
            f"**{_nombre(p)}** ({p.get('codigo_asignatura')}, ciclo {p.get('ciclo')})" for p in cursos
        )
        semestre = cursos[0].get("semestre", "")
        lineas.append(f"**{nombre}** figura como docente de la EPISI en el horario del semestre "
                      f"{semestre}. Dicta: {detalle}.")
        fuentes += cursos
    if len(nombres) > 1:
        lineas.insert(0, "Encontré a más de un docente con ese apellido:")
    lineas.append("*No tengo más datos personales de los docentes: solo lo que figura en los horarios publicados.*")
    return "\n\n".join(lineas), fuentes
