"""Presentación de fuentes: citas, metadatos y extractos de los fragmentos.

Lo usan la consola, Claude y el modo local. Todo se arma solo con los
metadatos reales del payload de Qdrant, así ninguna cita apunta a un dato
inventado.
"""

from __future__ import annotations

import re

from .analisis import tokenizar


def _valor(v) -> str | None:
    if v in (None, "", []):
        return None
    return str(v).strip() or None


def vigencia_pendiente(metadata: dict) -> bool:
    vigencia = str(metadata.get("vigencia") or "").lower()
    return "pendiente" in vigencia or "verificar" in vigencia or "no verificad" in vigencia


def rango_paginas(metadata: dict) -> str | None:
    inicio, fin = metadata.get("pagina_inicio"), metadata.get("pagina_fin")
    if inicio is None:
        return None
    if fin is None or fin == inicio:
        return f"pág. {inicio}"
    return f"págs. {inicio}-{fin}"


def campos_fuente(resultado: dict) -> list[tuple[str, str]]:
    """Pares (etiqueta, valor) con los metadatos reales que existan."""
    m = resultado.get("metadata") or {}
    documento = _valor(m.get("documento")) or resultado.get("fuente") or "desconocido"
    if _valor(m.get("titulo_documento")):
        documento = f"{documento} ({m['titulo_documento']})"

    asignatura = _valor(m.get("asignatura"))
    unidad = _valor(m.get("unidad"))
    if asignatura and unidad and asignatura.lower() in unidad.lower():
        unidad = None  # ya se muestra como asignatura

    campos = [
        ("Documento", documento),
        ("Periodo", _valor(m.get("semestre")) or _valor(m.get("periodo"))),
        ("Sección", _valor(m.get("seccion"))),
        ("Unidad", unidad),
        ("Capítulo", _valor(m.get("capitulo"))),
        ("Artículo", _valor(m.get("articulo"))),
        ("Título", _valor(m.get("titulo"))),
        ("Asignatura", asignatura),
        ("Código", _valor(m.get("codigo")) or _valor(m.get("codigo_asignatura"))),
        ("Créditos", _valor(m.get("creditos"))),
        ("Ciclo", _valor(m.get("ciclo"))),
        ("Páginas", rango_paginas(m)),
    ]
    return [(k, v) for k, v in campos if v]


def titulo_cita(resultado: dict) -> tuple[str, str]:
    """(source, title) para citar; solo usa metadatos reales del payload."""
    m = resultado.get("metadata") or {}
    source = _valor(m.get("documento")) or resultado.get("fuente") or "desconocido"
    seccion = _valor(m.get("seccion"))
    partes = [
        seccion.split(">")[-1].strip() if seccion else None,
        _valor(m.get("capitulo")),
        _valor(m.get("articulo")),
        _valor(m.get("titulo")),
        _valor(m.get("unidad")),
        rango_paginas(m),
    ]
    vistos, limpias = set(), []
    for p in partes:
        if p and p.lower() not in vistos:
            vistos.add(p.lower())
            limpias.append(p)
    title = " — ".join([source] + limpias)
    if vigencia_pendiente(m):
        title += " [vigencia pendiente de verificar]"
    return source, title


def fuente(resultado: dict) -> dict:
    """Fuente para la respuesta: {source, title, vigencia, vigencia_pendiente, chunk_id}."""
    source, title = titulo_cita(resultado)
    metadata = resultado.get("metadata") or {}
    return {
        "source": source,
        "title": title,
        "vigencia": metadata.get("vigencia"),
        "vigencia_pendiente": vigencia_pendiente(metadata),
        "chunk_id": resultado.get("chunk_id"),
    }


def extracto(texto: str, terminos: list[str], max_caracteres: int = 500) -> str:
    """Devuelve la parte del texto con más términos de la pregunta."""
    if len(texto) <= max_caracteres:
        return texto
    buscados = set(terminos)
    segmentos = [s for s in re.split(r"(?<=[.;:])\s+|\n+", texto) if s.strip()]
    if not segmentos or not buscados:
        return texto[:max_caracteres].rstrip() + "..."

    puntajes = [len(buscados & set(tokenizar(s))) for s in segmentos]
    mejor = max(range(len(segmentos)), key=lambda i: (puntajes[i], -i))
    ini = fin = mejor
    largo = len(segmentos[mejor])
    # Se amplía hacia los lados mientras quepa.
    while True:
        ampliado = False
        if fin + 1 < len(segmentos) and largo + len(segmentos[fin + 1]) + 1 <= max_caracteres:
            fin += 1
            largo += len(segmentos[fin]) + 1
            ampliado = True
        if ini > 0 and largo + len(segmentos[ini - 1]) + 1 <= max_caracteres:
            ini -= 1
            largo += len(segmentos[ini]) + 1
            ampliado = True
        if not ampliado:
            break
    salida = " ".join(segmentos[ini:fin + 1])[:max_caracteres].rstrip()
    return ("..." if ini > 0 else "") + salida + ("..." if fin < len(segmentos) - 1 else "")
