"""Análisis de preguntas para la búsqueda de SISBOT.

No usa ningún modelo de lenguaje: solo reglas. Extrae de la pregunta:
- términos normalizados (sin tildes, sin palabras vacías, con plural reducido)
  para la búsqueda por palabras (BM25);
- ciclo académico ("octavo ciclo", "ciclo VIII", "8vo ciclo" -> 8);
- códigos de asignatura ("1403-061");
- número de artículo o de servicio del TUSNE;
- años mencionados ("currículo 2018");
- intenciones (costos, horarios, malla curricular, calendario, etc.) que
  indican qué documentos conviene priorizar;
- asignaturas nombradas ("ing software 2" -> Ingeniería de Software II),
  comparando con el catálogo de cursos que arma el buscador.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# ---------------------------------------------------------------------------
# Normalización y tokens
# ---------------------------------------------------------------------------

STOPWORDS = set("""
a al algo algun alguna algunas alguno algunos ante antes asi aun cada como con
contra cual cuales cualquier de del desde donde dos e el ella ellas ello ellos
en entre era eran es esa esas ese eso esos esta estan estas este esto estos fue
fueron ha hace hacer han hasta hay la las le les lo los mas me mi mis mucho
muy nada ni no nos o otra otras otro otros para pero poco por porque puede
pueden puedo que quien se segun ser si sin sobre son su sus tambien tanto te
tengo tiene tienen todo todos tu tus un una unas uno unos usted y ya yo
cuanto cuanta cuantos cuantas debo debe quiero saber necesito favor dime
informacion universidad uns
""".split())

# Sinónimos que se agregan a la consulta por palabras (no a la semántica).
SINONIMOS = {
    "cuesta": ["costo"], "precio": ["costo"], "pagar": ["costo", "pago"],
    "monto": ["costo"], "tarifa": ["costo"], "soles": ["costo"],
    "nota": ["calificacion"], "calificacion": ["nota"],
    "malla": ["plan", "estudio"], "curso": ["asignatura"], "asignatura": ["curso"],
    "prerrequisito": ["requisito"], "profesor": ["docente"], "docente": ["profesor"],
    "reclamar": ["reclamo"], "titularme": ["titulo"], "bachillerato": ["bachiller"],
    # Lenguaje coloquial de los estudiantes (detectado en pruebas/golden.jsonl).
    "profe": ["docente", "profesor"], "profesora": ["docente"], "ensena": ["docente"],
    "matricularme": ["matricula"], "matricular": ["matricula"], "matriculo": ["matricula"],
    "cobran": ["costo"], "cobra": ["costo"], "cobrar": ["costo"],
    "jalo": ["desaprobada", "segunda"], "jale": ["desaprobada", "segunda"],
    "jalar": ["desaprobada"], "jalado": ["desaprobada"], "desaprobe": ["desaprobada"],
    "desaprobado": ["desaprobada"], "repetir": ["desaprobada", "segunda"],
    "jefe": ["director"], "coordinador": ["director"], "carrera": ["escuela"],
    "lab": ["laboratorio"], "labs": ["laboratorio"],
    "carnet": ["carne"], "sale": ["costo"],
}

_RE_TOKEN = re.compile(r"\d{4}-\d{2,4}|[a-z0-9]+")


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes (ñ -> n)."""
    texto = unicodedata.normalize("NFKD", str(texto).lower())
    return "".join(ch for ch in texto if not unicodedata.combining(ch))


def _raiz(palabra: str) -> str:
    """Reducción mínima de plurales: 'examenes'->'examen', 'costos'->'costo'."""
    if len(palabra) > 5 and palabra.endswith("es") and palabra[-3] in "lnrdz":
        return palabra[:-2]
    if len(palabra) > 4 and palabra.endswith("s"):
        return palabra[:-1]
    return palabra


# Numerales de asignaturas: "Software 2" y "Software II" deben coincidir.
_ARABIGO_A_ROMANO = {"1": "i", "2": "ii", "3": "iii", "4": "iv", "5": "v",
                     "6": "vi", "7": "vii", "8": "viii", "9": "ix", "10": "x"}
NUMERALES_ROMANOS = set(_ARABIGO_A_ROMANO.values())


def tokenizar(texto: str) -> list[str]:
    """Tokens para BM25. Conserva códigos tipo 1403-061 como un solo token.

    Los números del 1 al 10 se escriben en romano y se conservan los romanos
    sueltos ("i", "v"), para que "Software 2" encuentre "Software II" y que
    "Software I" no sea lo mismo que "Software II".
    """
    tokens = []
    for t in _RE_TOKEN.findall(normalizar(texto)):
        t = _ARABIGO_A_ROMANO.get(t, t)
        if t in STOPWORDS and t not in NUMERALES_ROMANOS:
            continue
        if len(t) > 1 or t.isdigit() or t in NUMERALES_ROMANOS:
            tokens.append(t if t in NUMERALES_ROMANOS else _raiz(t))
    return tokens


# ---------------------------------------------------------------------------
# Ciclos
# ---------------------------------------------------------------------------

ORDINALES = {
    "primer": 1, "primero": 1, "primera": 1, "segundo": 2, "segunda": 2,
    "tercer": 3, "tercero": 3, "tercera": 3, "cuarto": 4, "cuarta": 4,
    "quinto": 5, "quinta": 5, "sexto": 6, "sexta": 6, "septimo": 7,
    "setimo": 7, "septima": 7, "setima": 7, "octavo": 8, "octava": 8,
    "noveno": 9, "novena": 9, "decimo": 10, "decima": 10,
}
ROMANOS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7,
           "viii": 8, "ix": 9, "x": 10}
_SUFIJO_ORDINAL = r"(?:er|ro|do|to|vo|no|mo|°|º|o)?"
_PALABRA_CICLO = (r"(\d{1,2}" + _SUFIJO_ORDINAL + r"|" + "|".join(ORDINALES)
                  + r"|" + "|".join(sorted(ROMANOS, key=len, reverse=True)) + r")")
_RE_CICLO_DESPUES = re.compile(r"\bciclo\s+" + _PALABRA_CICLO + r"(?![a-z])")
_RE_CICLO_ANTES = re.compile(r"(?<![a-z0-9])" + _PALABRA_CICLO + r"\s+ciclo\b")


def numero_ciclo(valor) -> int | None:
    """Convierte 8, '8', 'VIII', 'Octavo Ciclo', '8vo' en 8."""
    if valor is None:
        return None
    if isinstance(valor, int):
        return valor if 1 <= valor <= 10 else None
    texto = normalizar(valor).replace("ciclo", "").strip()
    if not texto:
        return None
    digitos = re.match(r"^(\d{1,2})", texto)
    if digitos:
        n = int(digitos.group(1))
        return n if 1 <= n <= 10 else None
    if texto in ROMANOS:
        return ROMANOS[texto]
    return ORDINALES.get(texto.split()[0])


def detectar_ciclo(pregunta_norm: str) -> int | None:
    for patron in (_RE_CICLO_DESPUES, _RE_CICLO_ANTES):
        m = patron.search(pregunta_norm)
        if m:
            n = numero_ciclo(m.group(1))
            if n:
                return n
    return None


# ---------------------------------------------------------------------------
# Intenciones -> documentos a priorizar
# ---------------------------------------------------------------------------

# Cada intención se activa con alguna de sus expresiones (sobre texto
# normalizado) y prioriza los chunks cuyo archivo o documento coincide.
INTENCIONES = {
    "costos": {
        "patrones": [r"\bcost", r"\bcuest", r"\bprecio", r"\bpag(o|ar)\b", r"\btasa", r"\bcobr", r"\bcuanto (me )?(sale|vale)\b",
                     r"\bmonto", r"\bsoles\b", r"\btarifa", r"\btusne\b", r"\bderecho de pago"],
        # episi_info_web.jsonl trae el costo de matrícula, repitencia, carné,
        # bachiller y título (montos reportados a PRONABEC).
        "archivos": {"tusne.jsonl", "episi_info_web.jsonl", "faq_coloquial.jsonl"},
    },
    "escuela": {
        "patrones": [r"\bdirector", r"\bjefe de (la )?(carrera|escuela)", r"\bcoordinador", r"\bcontacto", r"\bcorreo", r"\btelefono", r"\banexo",
                     r"\blaboratorio", r"\bperfil del? (ingresante|egresado)", r"\bcampo laboral",
                     r"\btrabajar? de\b", r"\bsede", r"\bubicacion", r"\bdonde (queda|esta)",
                     r"\bfotos?\b", r"\bimagen", r"\bepisi\b", r"\bescuela\b"],
        "archivos": {"episi_info_web.jsonl", "faq_coloquial.jsonl"},
    },
    "sisbot": {
        # Preguntas sobre el propio asistente ("¿quién eres?", "¿quién te creó?").
        "patrones": [r"\bquien eres\b", r"\bque eres\b", r"\bcomo te llamas\b", r"\bquien te (creo|hizo|desarrollo|programo)", r"\btus (autores|creadores)\b", r"\bvisionx\b",
                     r"\bque (puedes|sabes) hacer\b", r"\ben que (me )?(puedes )?ayudar", r"\bpara que sirves\b",
                     r"\bsisbot\b", r"\beres (un |una )?(bot|robot|persona|humano|ia|inteligencia artificial|chatgpt)",
                     r"\bde donde sacas\b", r"\bguardas (mis|las) conversaciones", r"\bcomo funcionas\b", r"\bque modelo usas\b"],
        "archivos": {"sisbot_identidad.jsonl"},
    },
    "horario": {
        "patrones": [r"\bhorario", r"\ba que hora", r"\bque dias?\b", r"\bdocente", r"\bprofesor", r"\bprofe\b",
                     r"\bdicta", r"\bensena", r"\bquien (da|lleva|tiene) ",
                     r"\baula", r"\bgrupo", r"\blunes|\bmartes|\bmiercoles|\bjueves|\bviernes|\bsabado"],
        "archivos": {"horario.jsonl"},
    },
    "malla": {
        "patrones": [r"\bmalla", r"\bcurricul", r"\bplan de estudio", r"\bcredito", r"\bsumilla",
                     r"\bprerrequisit", r"\bpre-?requisit", r"\basignatura", r"\bcursos?\b",
                     r"\bperfil de(l)? egres", r"\bconvalida", r"\belectiv", r"\bcompetencia"],
        "archivos": {"mallacurricular.jsonl"},
    },
    "calendario": {
        "patrones": [r"\bcalendario", r"\bcronograma", r"\bfecha", r"\bcuando\b", r"\binicio de clase",
                     r"\bfin de(l)? (ciclo|semestre)", r"\bexamen(es)? (parcial|final|sustitutorio)",
                     r"\bvacacion", r"\breprogramacion"],
        "archivos": {"calendario.jsonl", "faq_coloquial.jsonl"},
    },
    "mesa_partes": {
        "patrones": [r"\bmesa de partes", r"\bexpediente", r"\btramite (virtual|digital|en linea)",
                     r"\bpresentar (un )?documento"],
        "archivos": {"tramites.jsonl", "faq_coloquial.jsonl"},
    },
    "fut": {
        "patrones": [r"\bfut\b", r"\bformato unico", r"\bformulario"],
        "archivos": {"fut.jsonl", "faq_coloquial.jsonl"},
    },
    "grados": {
        "patrones": [r"\bgrado", r"\btitulo profesional", r"\btitulacion", r"\btitularme",
                     r"\bbachiller", r"\btesis", r"\bsustentacion", r"\basesor"],
        "documentos": {"reglamento_gradosytitulos_2022.pdf"},
    },
    "estudiante": {
        "patrones": [r"\breglamento del estudiante", r"\bnota", r"\bcalificacion", r"\breclam",
                     r"\binasistencia", r"\bjustifica", r"\bevaluacion", r"\bsancion",
                     r"\bdesaprob", r"\bpromedio"],
        "documentos": {"REGLAMENTO DEL ESTUDIANTE 2024.pdf"},
    },
    "matricula": {
        "patrones": [r"\bmatricul", r"\breserva de matricula", r"\breanudacion", r"\babandono"],
        "documentos": {"Reglamento_de_Matricula_2016_actual_y_modificado.pdf",
                       "REGLAMENTO DEL ESTUDIANTE 2024.pdf"},
    },
    "estatuto": {
        "patrones": [r"\bestatuto"],
        "documentos": {"ESTATUTO_UNS2017.pdf"},
    },
    "siigaa": {
        "patrones": [r"\bsiiga", r"\bintranet", r"\bcontrasena", r"\busuario"],
        "documentos": {"Preguntas_frecuentes_SIIGAA_EPISI.pdf"},
    },
}

_RE_CODIGO = re.compile(r"\b\d{4}-\d{2,4}\b")
_RE_ARTICULO = re.compile(r"\bart(?:iculo|\.)?\s*(?:n(?:ro|umero)?\.?\s*)?(\d{1,3})\b")
_RE_SERVICIO = re.compile(r"\bservicio\s*(?:n(?:ro|umero)?\.?\s*[°º]?\s*)?(\d{1,3})\b")
_RE_ANIO = re.compile(r"\b(20[0-3]\d)\b")


@dataclass
class Analisis:
    pregunta: str
    normalizada: str
    terminos: list[str]
    terminos_expandidos: list[str]
    ciclo: int | None = None
    codigos: list[str] = field(default_factory=list)
    articulo: str | None = None
    servicio: str | None = None
    anios: list[int] = field(default_factory=list)
    intenciones: list[str] = field(default_factory=list)
    cursos: list[str] = field(default_factory=list)
    """Claves de las asignaturas nombradas en la pregunta (ver clave_curso)."""


# ---------------------------------------------------------------------------
# Asignaturas nombradas en la pregunta
# ---------------------------------------------------------------------------

_VACIAS_CURSO = {"de", "del", "la", "las", "el", "los", "y", "e", "en", "a", "para", "con"}
# Abreviaturas que usan los estudiantes -> palabras del nombre oficial.
ABREVIATURAS = {
    "ing": ["ingenieria"], "ingenieria": ["ingenieria"], "prog": ["programacion"],
    "soft": ["software"], "sofware": ["software"],
    "bd": ["base", "dato"], "bbdd": ["base", "dato"], "ia": ["inteligencia", "artificial"],
    "io": ["investigacion", "operacion"],
    "ti": ["tecnologia", "informacion"], "calc": ["calculo"], "mate": ["matematica"],
}


def clave_curso(nombre: str) -> str:
    """'Ingeniería de Software II' -> 'ingenieria software ii' (sin tildes,
    sin palabras vacías, plural reducido y numeral en romano)."""
    partes = []
    for t in re.findall(r"[a-z0-9]+", normalizar(nombre)):
        if t in _VACIAS_CURSO:
            continue
        t = _ARABIGO_A_ROMANO.get(t, t)
        partes.append(t if t in NUMERALES_ROMANOS else _raiz(t))
    return " ".join(partes)


_PALABRA_A_ROMANO = {"uno": "i", "dos": "ii", "tres": "iii"}

# Palabras del nombre que los estudiantes suelen omitir ("soft 2" = Ingeniería de Software II).
_OPCIONALES_CURSO = {"ingenieria"}


def _separar_numeral(clave: str) -> tuple[list[str], str | None]:
    partes = clave.split()
    if len(partes) > 1 and partes[-1] in NUMERALES_ROMANOS:
        return partes[:-1], partes[-1]
    return partes, None


def _parecida(palabra: str, candidatas: set[str]) -> bool:
    if palabra in candidatas:
        return True
    if len(palabra) < 5:
        return False
    # Tolera errores de tipeo: "sofware", "programcion", "inteligecia".
    return any(
        len(c) >= 4 and abs(len(c) - len(palabra)) <= 2
        and SequenceMatcher(None, palabra, c).ratio() >= 0.84
        for c in candidatas
    )


def detectar_cursos(pregunta_norm: str, catalogo: Iterable[str]) -> list[str]:
    """Devuelve las claves del catálogo cuyas palabras aparecen en la pregunta.

    - Todas las palabras del nombre deben aparecer (con tolerancia a errores).
    - Si la pregunta trae un numeral ("II", "2"), el curso debe tener ese
      numeral: "Software 2" no detecta "Software I".
    - Sin numeral en la pregunta se devuelven todas las versiones ("Base de
      Datos I" y "Base de Datos II"): la pregunta es ambigua.
    - Gana el nombre más completo ("Aplicaciones de Inteligencia Artificial I"
      frente a "Inteligencia Artificial").
    """
    # Quitar "ciclo II", "8vo ciclo", etc. para no confundirlos con numerales.
    texto = _RE_CICLO_DESPUES.sub(" ", _RE_CICLO_ANTES.sub(" ", pregunta_norm))
    palabras: set[str] = set()
    numerales: set[str] = set()
    for t in re.findall(r"[a-z0-9]+", texto):
        t = _ARABIGO_A_ROMANO.get(t) or _PALABRA_A_ROMANO.get(t) or t
        if t in NUMERALES_ROMANOS:
            numerales.add(t)
        elif t not in _VACIAS_CURSO:
            palabras.update(ABREVIATURAS.get(t, [_raiz(t)]))
    if not palabras:
        return []

    puntajes: dict[str, float] = {}
    for clave in catalogo:
        base, numeral = _separar_numeral(clave)
        requeridas = [p for p in base if p not in _OPCIONALES_CURSO] or base
        if not base or not all(_parecida(p, palabras) for p in requeridas):
            continue
        if numeral and numerales and numeral not in numerales:
            continue
        if len(requeridas) == 1 and numeral and numeral not in numerales:
            continue  # "tesis" a secas no es "Tesis II"
        if len(requeridas) == 1 and len(base) > 1 and not (numeral and numeral in numerales):
            if not any(p in palabras for p in base if p not in requeridas):
                continue  # "requisitos" a secas no es "Ingeniería de Requisitos"
        opcionales = sum(1 for p in base if p not in requeridas and p in palabras)
        puntajes[clave] = len(requeridas) + 0.5 * opcionales + (1 if numeral and numeral in numerales else 0)
    if not puntajes:
        return []

    mejor = max(puntajes.values())
    elegidos = {c for c, p in puntajes.items() if p == mejor}
    # El mismo curso escrito sin numeral en otro documento ("Aplicaciones
    # Distribuidas" en la malla y "APLICACIONES DISTRIBUIDAS I" en el horario).
    bases = {" ".join(_separar_numeral(c)[0]) for c in elegidos}
    elegidos |= {c for c in puntajes if c in bases}
    return sorted(elegidos)


def nombre_presentable(nombre: str) -> str:
    """'BASE DE DATOS II' -> 'Base de Datos II' (los nombres del horario vienen en mayúsculas)."""
    if not nombre.isupper():
        return nombre
    romanos = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "TI"}
    palabras = []
    for n, p in enumerate(nombre.split()):
        if p in romanos:
            palabras.append(p)
        elif n > 0 and p.lower() in _VACIAS_CURSO:
            palabras.append(p.lower())
        else:
            palabras.append(p.capitalize())
    return " ".join(palabras)


def analizar(pregunta: str, catalogo_cursos: Iterable[str] = ()) -> Analisis:
    norm = normalizar(pregunta)
    terminos = tokenizar(pregunta)
    expandidos = list(terminos)
    for t in terminos:
        expandidos.extend(_raiz(s) for s in SINONIMOS.get(t, []))

    cursos = detectar_cursos(norm, catalogo_cursos)
    # El nombre oficial del curso se agrega a la búsqueda por palabras: así
    # "ing sofware 2" también busca "ingenieria software ii".
    for clave in cursos:
        expandidos.extend(t for t in clave.split() if t not in expandidos)

    articulo = _RE_ARTICULO.search(norm)
    servicio = _RE_SERVICIO.search(norm)
    intenciones = [
        nombre for nombre, conf in INTENCIONES.items()
        if any(re.search(p, norm) for p in conf["patrones"])
    ]
    return Analisis(
        pregunta=pregunta,
        normalizada=norm,
        terminos=terminos,
        terminos_expandidos=expandidos,
        ciclo=detectar_ciclo(norm),
        codigos=_RE_CODIGO.findall(norm),
        articulo=articulo.group(1) if articulo else None,
        servicio=servicio.group(1) if servicio else None,
        anios=[int(a) for a in _RE_ANIO.findall(norm)],
        intenciones=intenciones,
        cursos=cursos,
    )
