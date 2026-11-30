@echo off
rem Acha um Python 3.11 ou mais novo e guarda o comando em PY (usado por PAINEL.bat e RODAR.bat).
rem Ordem: 3.12 e 3.11 (os testados), depois o "py -3" e o "python" do computador, se forem 3.11+.
set "PY="
for %%V in (3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo.
  echo Nao achei o Python 3.11 ou mais novo neste computador.
  echo Instale em https://www.python.org/downloads/ - na instalacao, marque "Add python.exe to PATH" -
  echo e abra este arquivo de novo.
  echo.
)
