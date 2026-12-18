"""Ubicación de las aulas: responde "¿dónde queda...?" al instante y avisa qué
caminos puede mostrar la maqueta 3D.

Los datos salen de data/aulas.json, el mismo archivo que usa modelo3d/. Si lo
cambias, reinicia servidor.py y vuelve a compilar la maqueta.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .analisis import normalizar
from .respuesta import RespuestaRAG

AULAS: list[dict] = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "aulas.json").read_text(encoding="utf-8"))
PISOS = {1: "primer piso", 2: "segundo piso", 3: "tercer piso"}
MAX_AULAS = 3                   # si se nombran más, basta con abrir el buscador

_ROMANO = {"1": "i", "2": "ii", "3": "iii"}
_NUMERO = {"uno": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6"}
_N = r"(?:0?\d|" + "|".join(_NUMERO) + r")\b"
_TIPO = r"\b(aula|salon|laboratorio|lab|taller)(?:e?s)?(?![a-z])\.?"
_NEXO = r"\s*(?:(?:de|del|la|el|los|las|n[°o]?\.?|nro\.?|numero)(?![a-z])\s*|#\s*)*"


def _alias(texto: str) -> str:
    """"informaticas 2" e "informatica ii" quedan iguales."""
    texto = re.sub(r"\binformaticas\b", "informatica", normalizar(texto))
    return re.sub(r"\binformatica ([123])\b", lambda m: "informatica " + _ROMANO[m[1]], texto)


_POR_NUMERO = {(m[1].lower(), int(m[2])): a for a in AULAS
               if (m := re.fullmatch(r"(Aula|Laboratorio) (\d+)", a["nombre"]))}
_POR_ALIAS = {_alias(x): a for a in AULAS for x in a["alias"]}
_ALIAS = "(" + "|".join(sorted(map(re.escape, _POR_ALIAS), key=len, reverse=True)) + r")\b"

_RE_NUMERADA = re.compile(_TIPO + _NEXO + rf"({_N}(?:\s*(?:,|y|e|o)\s*(?:el\s+|la\s+)?{_N})*)")
_RE_NOMBRADA = re.compile(_TIPO + _NEXO + r"(?:aplicaciones\s+(?:de\s+)?(?=informatica))?" + _ALIAS)

_DONDE = (r"(?:a?donde\s+(?:queda|esta|es|son|se\s+(?:encuentra|ubica)|puedo\s+encontrar|encuentro|ubico|hay)n?"
          r"|en\s+(?:que|cual)\s+(?:piso|nivel|parte|lugar)(?:\s+(?:queda|esta|es|se\s+(?:encuentra|ubica))n?)?"
          r"|como\s+(?:puedo\s+)?(?:llego|llegar|voy|ir|se\s+(?:llega|va)|encuentro|encontrar|hago\s+para\s+(?:llegar|ir))"
          r"|ubicacion|ubicad[oa]s?|ubicame|llevame|guiame|(?:el\s+)?camino|(?:la\s+)?ruta|por\s+donde"
          r"|(?:quiero|necesito|tengo\s+que)\s+(?:ir|llegar)|busco|a?donde(?=\s+(?:el|la|los|las)\b))")
_RE_DONDE = re.compile(rf"\b{_DONDE}\b")
# "¿Dónde queda redes?": sin decir "laboratorio", solo si no hay nada más en la pregunta
_RE_SOLO_ALIAS = re.compile(rf"\W*(?:y\s+)?{_DONDE}\s+(?:(?:a|al|el|la|hacia|de|del)\s+)*{_ALIAS}\W*")
_RE_TODAS = re.compile(rf"\W*{_DONDE}\s+(?:(?:a|todos|todas|los|las|el)\s+)*(aula|salon|laboratorio|lab)(?:e?s)\b"
                       r"(?:\s+(?:de|en)\s+(?:la\s+)?(?:escuela|epis[i]?|sistemas|facultad))?\W*")
# La pregunta nombra un aula, pero pide otra cosa: responde el buscador de documentos
_RE_OTRO_TEMA = re.compile(r"\b(horarios?|cursos?|clases?|asignaturas?|docentes?|profesor\w*|profe|dicta\w*|reserv\w*|permisos?"
                           r"|solicit\w*|document\w*|reglament\w*|cuant[oa]s?|equip\w*|computador\w*|pcs?|encargad\w*|responsable\w*)\b")
_RE_SEGUIMIENTO = re.compile(r"\W*(y|e|tambien|ahora)\b")


def mencionadas(pregunta: str) -> list[dict]:
    """Aulas nombradas en el texto, en orden y sin repetir."""
    texto = _alias(pregunta)
    halladas: list[tuple[int, dict]] = []
    for m in _RE_NUMERADA.finditer(texto):
        tipo = "aula" if m[1] in ("aula", "salon") else "laboratorio" if m[1] != "taller" else ""
        for n in re.findall(_N, m[2]):
            a = _POR_NUMERO.get((tipo, int(_NUMERO.get(n, n))))
            if a:
                halladas.append((m.start(), a))
    halladas += [(m.start(), _POR_ALIAS[m[2]]) for m in _RE_NOMBRADA.finditer(texto)]
    solo = _RE_SOLO_ALIAS.fullmatch(texto)
    if solo:
        halladas.append((0, _POR_ALIAS[solo[1]]))
    unicas = {a["id"]: a for _, a in sorted(halladas, key=lambda x: x[0])}
    return list(unicas.values())


def botones(pregunta: str) -> list[dict]:
    """Caminos que el chat ofrece ver en 3D. Un id vacío abre el buscador de aulas."""
    if _RE_TODAS.fullmatch(_alias(pregunta)):
        return [{"id": "", "nombre": ""}]
    aulas = mencionadas(pregunta)
    if len(aulas) > MAX_AULAS:
        return [{"id": "", "nombre": ""}]
    return [{"id": a["id"], "nombre": a["nombre"]} for a in aulas]


def _titulo(a: dict) -> str:
    return f"{a['nombre']} ({a['detalle']})" if a["detalle"] else a["nombre"]


def _pide_lugar(pregunta: str) -> bool:
    texto = _alias(pregunta)
    if any(r.fullmatch(texto.strip(" ¿?¡!.")) for r in (_RE_NUMERADA, _RE_NOMBRADA)):
        return True                     # escribió solo "laboratorio de redes"
    return bool(_RE_DONDE.search(texto)) and not _RE_OTRO_TEMA.search(texto)


def responder(pregunta: str, historial: list[dict] | None = None) -> RespuestaRAG | None:
    """Respuesta directa si preguntan dónde queda un aula; None si preguntan otra cosa."""
    todas = _RE_TODAS.fullmatch(_alias(pregunta))
    if todas:
        tipo = "Aula" if todas[1] in ("aula", "salon") else "Laboratorio"
        lineas = []
        for piso, nombre in PISOS.items():
            aqui = [_titulo(a) for a in AULAS if a["piso"] == piso and a["nombre"].startswith(tipo)]
            if aqui:
                lineas.append(f"- **{nombre.capitalize()}:** {', '.join(aqui)}.")
        que = "Las aulas" if tipo == "Aula" else "Los laboratorios"
        return RespuestaRAG(f"{que} de la escuela están al fondo del patio:\n\n" + "\n".join(lineas), motor="directa")

    aulas = mencionadas(pregunta)
    if not aulas:
        return None
    if not _pide_lugar(pregunta):
        # "¿Y el laboratorio 6?" después de haber preguntado por otra aula
        anterior = next((m["content"] for m in reversed(historial or []) if m["role"] == "user"), "")
        sigue = _RE_SEGUIMIENTO.match(normalizar(pregunta)) and len(pregunta.split()) <= 8
        if not (sigue and not _RE_OTRO_TEMA.search(_alias(pregunta)) and mencionadas(anterior) and _pide_lugar(anterior)):
            return None
    partes = [f"El **{_titulo(a)}** está en el **{PISOS[a['piso']]}**. {a['guia']}" for a in aulas]
    return RespuestaRAG(partes[0] if len(partes) == 1 else "\n".join(f"- {p}" for p in partes), motor="directa")
