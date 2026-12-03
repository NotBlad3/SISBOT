@echo off
REM Fase 2: levanta el entorno aislado y corre todas las pruebas.
cd /d "%~dp0"
if not exist pruebas\resultados mkdir pruebas\resultados
set LOG=pruebas\resultados\log_fase2_pruebas.txt
echo INICIO %DATE% %TIME% > %LOG%
docker compose -f docker-compose.pruebas.yml --profile pruebas up --build --abort-on-container-exit --exit-code-from pruebas >> %LOG% 2>&1
echo EXIT %ERRORLEVEL% >> %LOG%
docker compose -f docker-compose.pruebas.yml --profile pruebas down >> %LOG% 2>&1
echo FIN %DATE% %TIME% >> %LOG%
