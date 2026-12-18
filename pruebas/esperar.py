"""Espera a que una URL responda (p. ej. Qdrant) antes de seguir.

Uso: python pruebas/esperar.py http://qdrant:6333/readyz [segundos]
"""
import sys
import time
import urllib.request

url = sys.argv[1]
limite = time.monotonic() + float(sys.argv[2] if len(sys.argv) > 2 else 120)
while True:
    try:
        urllib.request.urlopen(url, timeout=5)
        print(f"Listo: {url}")
        break
    except Exception as e:  # noqa: BLE001
        if time.monotonic() > limite:
            sys.exit(f"No respondió a tiempo: {url} ({e})")
        time.sleep(2)
