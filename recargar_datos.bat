@echo off
REM Vuelve a cargar TODOS los fragmentos en Qdrant (necesario cuando se edita un chunk existente).
cd /d "%~dp0"
docker compose up -d
.\venv\Scripts\python.exe cargar_chunks.py --completo
pause
