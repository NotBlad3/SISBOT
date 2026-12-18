"""Registra CPU y memoria de los contenedores mientras corren las pruebas.

Se ejecuta en tu PC (fuera de Docker), en otra terminal:
    python pruebas/monitor_recursos.py            # Ctrl+C para terminar
Guarda pruebas/resultados/recursos_<fecha>.csv y muestra el pico de cada contenedor.
"""
import csv
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

PREFIJO = "sisbot-pruebas"
salida = Path(__file__).resolve().parent / "resultados" / f"recursos_{datetime.now():%Y-%m-%d_%H%M%S}.csv"
salida.parent.mkdir(parents=True, exist_ok=True)
picos: dict[str, tuple[float, str]] = {}


def a_mb(texto: str) -> float:
    numero = float("".join(c for c in texto if c.isdigit() or c == ".") or 0)
    unidad = texto.lower()
    return numero * (1024 if "gib" in unidad or "gb" in unidad else 1 / 1024 if "kib" in unidad or "kb" in unidad else 1)


print(f"Midiendo cada 2 s → {salida} (Ctrl+C para terminar)")
with open(salida, "w", newline="", encoding="utf-8") as f:
    escritor = csv.writer(f)
    escritor.writerow(["hora", "contenedor", "cpu_%", "memoria_mb", "memoria_%"])
    try:
        while True:
            salida_docker = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
                capture_output=True, text=True, check=False,
            ).stdout
            hora = datetime.now().strftime("%H:%M:%S")
            for linea in salida_docker.splitlines():
                d = json.loads(linea)
                if not d["Name"].startswith(PREFIJO):
                    continue
                mem = a_mb(d["MemUsage"].split("/")[0])
                escritor.writerow([hora, d["Name"], d["CPUPerc"].rstrip("%"), round(mem), d["MemPerc"].rstrip("%")])
                if mem > picos.get(d["Name"], (0, ""))[0]:
                    picos[d["Name"]] = (mem, hora)
            f.flush()
            time.sleep(2)
    except KeyboardInterrupt:
        pass
print("\nPico de memoria por contenedor:")
for nombre, (mem, hora) in sorted(picos.items()):
    print(f"  {nombre}: {mem:,.0f} MB a las {hora}")
