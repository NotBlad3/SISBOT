@echo off
REM Enciende las bases de datos (Docker), instala lo que falte y abre el servidor.
cd /d "%~dp0"
docker compose up -d
if errorlevel 1 (
  echo.
  echo No se pudo usar Docker. Abre Docker Desktop, espera a que cargue y vuelve a intentar.
  pause
  exit /b 1
)
.\venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt
.\venv\Scripts\python.exe servidor.py
pause
