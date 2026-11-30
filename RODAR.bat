@echo off
cd /d "%~dp0"
call "%~dp0achar_python.bat"
if not defined PY (
  pause
  exit /b 1
)
%PY% -m robo rodar
if "%1"=="" (
  if exist "saida\ultima\vitrine.html" start "" "saida\ultima\vitrine.html"
  pause
)
