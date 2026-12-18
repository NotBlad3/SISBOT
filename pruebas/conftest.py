"""Configuración común de pytest: comprueba el servidor y escribe el reporte.

Cada prueba registra lo que pasó (pregunta, respuesta, latencia, veredicto) con
el fixture `registrar`. Al terminar se guardan en pruebas/resultados/<fecha>/:
    resultados.jsonl   una línea por llamada (para revisar o comparar corridas)
    resumen.md         aprobados por categoría, latencias y causas de fallo
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluacion  # noqa: E402

REGISTROS: list[dict] = []
INFO_SERVIDOR: dict = {}


@pytest.fixture(scope="session", autouse=True)
def servidor_activo():
    info = evaluacion.salud()
    if info is None:
        pytest.exit(
            f"El chatbot no responde en {evaluacion.URL}. Inícialo (o levanta Docker) "
            "y vuelve a correr las pruebas.", returncode=2,
        )
    INFO_SERVIDOR.update(info)
    return info


@pytest.fixture(scope="session")
def depuracion() -> bool:
    """True si el servidor corre con DEPURACION=true (expone /api/buscar)."""
    return evaluacion.buscar("prueba", 1).estado == 200


@pytest.fixture
def registrar(request):
    def _registrar(**datos):
        datos.setdefault("prueba", request.node.name)
        REGISTROS.append(datos)
    return _registrar


def _percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    valores = sorted(valores)
    k = min(len(valores) - 1, max(0, round(p / 100 * (len(valores) - 1))))
    return valores[k]


def pytest_sessionfinish(session, exitstatus):
    if not REGISTROS:
        return
    carpeta = Path(__file__).resolve().parent / "resultados" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    carpeta.mkdir(parents=True, exist_ok=True)
    with open(carpeta / "resultados.jsonl", "w", encoding="utf-8") as f:
        for r in REGISTROS:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    respuestas = [r for r in REGISTROS if r.get("tipo") == "respuesta"]
    por_categoria: dict[str, list[bool]] = defaultdict(list)
    for r in respuestas:
        por_categoria[r["categoria"]].append(r["ok"])
    latencias = [r["segundos"] for r in respuestas if r.get("estado") == 200]
    causas = Counter(r["causa"] for r in respuestas if not r["ok"])
    motores = Counter(r.get("motor") for r in respuestas)

    lineas = [
        f"# Resultados de pruebas — {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"Servidor: {evaluacion.URL} — {INFO_SERVIDOR.get('descripcion', '?')}",
        "",
        "## Respuestas por categoría",
        "",
        "| Categoría | Aprobadas | % |",
        "|---|---|---|",
    ]
    for categoria, oks in sorted(por_categoria.items()):
        lineas.append(f"| {categoria} | {sum(oks)}/{len(oks)} | {sum(oks) / len(oks):.0%} |")
    total = [ok for oks in por_categoria.values() for ok in oks]
    if total:
        lineas.append(f"| **Total** | **{sum(total)}/{len(total)}** | **{sum(total) / len(total):.0%}** |")

    recuperacion = [r for r in REGISTROS if r.get("tipo") == "recuperacion"]
    if recuperacion:
        a1 = sum(r["acierto@1"] for r in recuperacion) / len(recuperacion)
        a3 = sum(r["acierto@3"] for r in recuperacion) / len(recuperacion)
        lineas += ["", "## Recuperación (solo buscador)", "",
                   f"acierto@1: {a1:.0%} · acierto@3: {a3:.0%} · casos: {len(recuperacion)}"]

    if latencias:
        lineas += [
            "", "## Latencia de /api/chat", "",
            f"p50: {statistics.median(latencias):.1f} s · p95: {_percentil(latencias, 95):.1f} s · "
            f"máx: {max(latencias):.1f} s · respuestas: {len(latencias)}",
        ]
    lineas += ["", "## Quién respondió", "", ", ".join(f"{m}: {n}" for m, n in motores.items())]
    if causas:
        lineas += ["", "## Causa probable de los fallos", "",
                   ", ".join(f"{c}: {n}" for c, n in causas.most_common()),
                   "", "Ver pruebas/README.md → Guía de diagnóstico.", "",
                   "## Detalle de fallos", ""]
        for r in respuestas:
            if not r["ok"]:
                lineas.append(f"- **{r['id']}** ({r['causa']}) — {r['pregunta']}")
                lineas += [f"  - {f}" for f in r["fallos"]]
                lineas.append(f"  - Respuesta: {r.get('texto', '')[:300]!r}")
                if r.get("recuperados") is not None:
                    lineas.append(f"  - Recuperados: {r['recuperados']}")
    (carpeta / "resumen.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"\n\nReporte: {carpeta / 'resumen.md'}")
