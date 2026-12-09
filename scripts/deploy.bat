@echo off
REM Lanzador: ejecuta deploy.ps1 sin cambiar la politica de ejecucion del equipo.
REM Uso: scripts\deploy.bat rg-cia-search-ent ciasearch eastus2
if "%~2"=="" (
  echo Uso: %~nx0 ^<resource-group^> ^<prefix^> [location]
  exit /b 1
)
set "LOC_ARG="
if not "%~3"=="" set "LOC_ARG=-Location %3"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" -ResourceGroup %1 -Prefix %2 %LOC_ARG%
exit /b %ERRORLEVEL%
