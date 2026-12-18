"""Convierte un PDF con texto en fragmentos para el buscador de SISBOT.

1. Extrae el texto página por página (PDFium; no usa internet ni la API).
2. Quita encabezados y pies repetidos y los números de página.
3. Reconstruye los párrafos y detecta títulos, capítulos y artículos.
4. Corta cada sección en fragmentos de hasta MAX_PALABRAS, sin partir oraciones,
   recordando de qué página salió cada uno para poder citarla.

Los PDF escaneados (fotos) no tienen texto: se rechazan con un aviso claro.
"""

from __future__ import annotations

import re
import threading
from collections import Counter

import pypdfium2 as pdfium

MAX_PALABRAS = 180          # el modelo de embeddings lee hasta 512 tokens
MIN_PALABRAS = 5            # igual que cargar_chunks.py
MAX_PAGINAS = 600
MIN_LETRAS_PAGINA = 25      # con menos letras se considera una página sin texto

_PDFIUM = threading.Lock()  # PDFium no admite varios hilos a la vez

_RE_ARTICULO = re.compile(r"^(art[íi]culo|art\.)\s*(?:n\s*[.°ºo]+\s*)?(\d+|único)\s*[°º]?\s*[.\-–—:]*\s*(.*)$", re.I)
_RE_CAPITULO = re.compile(r"^(t[íi]tulo|cap[íi]tulo|secci[óo]n|anexo)\s+(?:n\s*[.°º]+\s*)?([ivxlc]+|\d+|[a-z]|preliminar|[úu]nico|primer[oa]?|segund[oa]|tercer[oa]?)\b[\s.:\-–—]*(.*)$", re.I)
_RE_NUMERADO = re.compile(r"^((?:\d{1,2}\.){1,4}\d{0,2}|[IVX]{1,5}\.)\s+(\S.*)$")
_RE_VINETA = re.compile(r"^\s*(?:[•▪●■◦‣\-–—*✓]\s+|[a-zñ]\)\s|[a-z]\.\s|\d{1,2}\)\s)")
_RE_NUM_PAGINA = re.compile(r"^(?:p[áa]g(?:ina|\.)?\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?(?:\s*(?:de|/)\s*\d{1,4})?$", re.I)


class ErrorPdf(Exception):
    """Problema del PDF que se le puede mostrar al administrador."""


def _paginas(datos: bytes) -> tuple[list[list[str]], str]:
    """Líneas de cada página y el título que declara el PDF."""
    with _PDFIUM:
        try:
            doc = pdfium.PdfDocument(datos)
        except pdfium.PdfiumError as e:
            if "password" in str(e).lower():
                raise ErrorPdf("El PDF está protegido con contraseña. Quítasela y vuelve a subirlo.") from None
            raise ErrorPdf("No se pudo abrir: el archivo está dañado o no es un PDF.") from None
        try:
            if len(doc) > MAX_PAGINAS:
                raise ErrorPdf(f"El PDF tiene {len(doc)} páginas; el máximo es {MAX_PAGINAS}. Divídelo en partes.")
            paginas = []
            for pagina in doc:
                hoja = pagina.get_textpage()
                texto = hoja.get_text_bounded()
                hoja.close()
                pagina.close()
                # PDFium marca con U+FFFE (o U+0002) las palabras cortadas con guion a fin de línea.
                texto = re.sub("[￾\x02]\\s*", "", texto.replace("\r", "")).replace("­", "")
                texto = re.sub(r"[\x00-\x08\x0b-\x1f-]", " ", texto)
                paginas.append([" ".join(linea.split()) for linea in texto.split("\n")])
            titulo = " ".join((doc.get_metadata_value("Title") or "").split())
        finally:
            doc.close()
    return paginas, titulo


def _huella(linea: str) -> str:
    return re.sub(r"\d+", "#", linea.lower())


def _quitar_repetidos(paginas: list[list[str]]) -> list[list[str]]:
    """Elimina encabezados y pies: líneas del borde que se repiten en la mitad de las páginas (mínimo 3)."""
    limpias = [[x for x in p if x] for p in paginas]
    cuenta: Counter = Counter()
    for p in limpias:
        cuenta.update({_huella(x) for x in p[:4] + p[-4:]})
    minimo = max(3, 0.5 * sum(1 for p in limpias if p))
    salida = []
    for p in limpias:
        n = len(p)
        salida.append([
            x for i, x in enumerate(p)
            if not ((i < 4 or i >= n - 4) and (
                (cuenta[_huella(x)] >= minimo and not _RE_ARTICULO.match(x) and not _RE_CAPITULO.match(x))
                or ((i < 2 or i >= n - 2) and _RE_NUM_PAGINA.match(x))))
        ])
    return salida


def _es_mayuscula(linea: str) -> bool:
    letras = [c for c in linea if c.isalpha()]
    return len(letras) >= 4 and sum(c.isupper() for c in letras) / len(letras) > 0.9


def _tipo(linea: str) -> str | None:
    """articulo | capitulo | titulo | vineta | fila | None (texto corrido)."""
    if m := _RE_ARTICULO.match(linea):
        # "artículo 12 del reglamento..." en medio de una oración no es un encabezado.
        if m.group(1)[0].isupper() and not re.match(r"(de|del|y|e|o|que|en|se)\b", m.group(3)):
            return "articulo"
    if (m := _RE_CAPITULO.match(linea)) and m.group(1)[0].isupper() and len(linea.split()) <= 16 \
            and not re.match(r"(de|del|y|que|en)\b", m.group(3)):
        return "capitulo"
    if len(linea.split()) <= 16 and not linea.endswith((",", ";")):
        numerado = _RE_NUMERADO.match(linea)
        if _es_mayuscula(linea) or (numerado and len(linea.split()) <= 12 and numerado.group(2)[0].isupper()
                                    and not linea.endswith(".")):
            return "titulo"
    if _RE_VINETA.match(linea) or _RE_NUMERADO.match(linea):
        return "vineta"
    if len(linea.split()) <= 20 and len(re.findall(r"\d+", linea)) >= 3:
        return "fila"           # probable fila de una tabla
    return None


def _secciones(paginas: list[list[str]]) -> list[dict]:
    """[{capitulo, articulo, titulo, parrafos: [(texto, página)]}]"""
    secciones: list[dict] = []
    capitulo = None
    actual: dict = {"capitulo": None, "articulo": None, "titulo": None, "parrafos": []}
    anterior = None       # tipo de la línea previa, para unir títulos de varias líneas

    def nueva(articulo=None, titulo=None) -> dict:
        if actual["parrafos"]:
            secciones.append(actual)
        return {"capitulo": capitulo, "articulo": articulo, "titulo": titulo, "parrafos": []}

    for n_pagina, lineas in enumerate(paginas, 1):
        for linea in lineas:
            tipo = _tipo(linea)
            if tipo == "articulo":
                m = _RE_ARTICULO.match(linea)
                actual = nueva(articulo=f"Artículo {m.group(2)}")
                if m.group(3):
                    actual["parrafos"].append([m.group(3), n_pagina])
            elif tipo == "capitulo":
                capitulo = linea
                actual = nueva()
            elif tipo == "titulo":
                if anterior == "capitulo" and _es_mayuscula(linea):
                    capitulo = f"{capitulo} {linea}"
                    actual["capitulo"] = capitulo
                    tipo = "capitulo"
                elif anterior == "titulo" and not actual["parrafos"] and _es_mayuscula(linea) \
                        and _es_mayuscula(actual["titulo"] or "") and len((actual["titulo"] + linea).split()) <= 24:
                    actual["titulo"] += " " + linea
                else:
                    actual = nueva(titulo=linea)
            else:
                parrafos = actual["parrafos"]
                previo = parrafos[-1][0] if parrafos else ""
                sigue = previo and tipo != "vineta" and not (tipo == anterior == "fila") and not (
                    previo.endswith((".", ":", ";")) and (linea[0].isupper() or linea[0] in "¿¡\"“"))
                if sigue:
                    parrafos[-1][0] += " " + linea
                else:
                    parrafos.append([linea, n_pagina])
            anterior = tipo
    nueva()
    return secciones


def _partir(texto: str) -> list[str]:
    """Trozos de hasta MAX_PALABRAS, cortando entre oraciones cuando se puede."""
    if len(texto.split()) <= MAX_PALABRAS:
        return [texto]
    trozos: list[str] = []
    for oracion in re.split(r"(?<=[.;:])\s+(?=\S)", texto):
        palabras = oracion.split()
        for i in range(0, len(palabras), MAX_PALABRAS):
            trozo = " ".join(palabras[i:i + MAX_PALABRAS])
            if trozos and len(trozos[-1].split()) + len(trozo.split()) <= MAX_PALABRAS:
                trozos[-1] += " " + trozo
            else:
                trozos.append(trozo)
    return trozos


def _fragmentos(secciones: list[dict]) -> list[dict]:
    salida: list[dict] = []
    for n, s in enumerate(secciones, 1):
        encabezado = " — ".join(x for x in (s["articulo"], s["titulo"]) if x)
        bloques: list[list] = []          # [texto, pág. inicial, pág. final]
        for parrafo, pagina in s["parrafos"]:
            for trozo in _partir(parrafo):
                if bloques and len(bloques[-1][0].split()) + len(trozo.split()) <= MAX_PALABRAS:
                    bloques[-1][0] += "\n" + trozo
                    bloques[-1][2] = pagina
                else:
                    bloques.append([trozo, pagina, pagina])
        for parte, (texto, inicio, fin) in enumerate(bloques, 1):
            if parte == 1 and encabezado:
                texto = f"{encabezado}. {texto}"
            if len(texto.split()) < MIN_PALABRAS:
                continue
            salida.append({
                "seccion": n, "parte": parte, "texto": texto,
                "capitulo": s["capitulo"], "articulo": s["articulo"], "titulo": s["titulo"],
                "pagina_inicio": inicio, "pagina_fin": fin,
            })
    return salida


def leer_pdf(datos: bytes) -> dict:
    """{"titulo", "paginas", "fragmentos", "avisos"}; lanza ErrorPdf si no sirve."""
    if b"%PDF" not in datos[:1024]:
        raise ErrorPdf("El archivo no es un PDF.")
    paginas, titulo = _paginas(datos)
    sin_texto = [i for i, p in enumerate(paginas, 1) if sum(c.isalpha() for x in p for c in x) < MIN_LETRAS_PAGINA]
    if len(sin_texto) == len(paginas):
        raise ErrorPdf("Este PDF no tiene texto: parece escaneado (es una foto). Por ahora solo se aceptan "
                       "PDF en los que puedas seleccionar las letras.")
    fragmentos = _fragmentos(_secciones(_quitar_repetidos(paginas)))
    if not fragmentos:
        raise ErrorPdf("No se encontró texto suficiente en el PDF.")

    avisos = []
    if sin_texto:
        lista = ", ".join(map(str, sin_texto[:12])) + ("…" if len(sin_texto) > 12 else "")
        avisos.append(f"Páginas sin texto que se pueda leer (¿imágenes o en blanco?): {lista}.")
    letras = "".join(f["texto"] for f in fragmentos)
    raros = sum(c == "�" or "" <= c <= "" for c in letras)
    if raros > 0.01 * len(letras):
        avisos.append("Hay símbolos que no se leyeron bien. Revisa la vista previa antes de agregarlo.")
    cortas = [x for p in paginas for x in p if x]
    con_cifras = sum(len(re.findall(r"\d+", x)) >= 3 for x in cortas)
    if cortas and con_cifras / len(cortas) > 0.25:
        avisos.append("Parece tener tablas u horarios. Las filas pueden haberse mezclado: revisa la vista previa.")
    return {"titulo": titulo, "paginas": len(paginas), "fragmentos": fragmentos, "avisos": avisos}
