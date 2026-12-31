@echo off
rem Sistema operacional: Windows. No macOS e Linux, use clonar_repositorios.sh.
rem Clona o codigo e os repositorios de legislacao numa pasta base, lado a lado.
rem   clonar_repositorios.cmd           todos
rem   clonar_repositorios.cmd to sp     so esses (nomes sem o prefixo "legislacao-")
rem Pula os ja clonados. Nao liga os repositorios: isso so e suportado no macOS e Linux.
setlocal
set "TODOS=federal ac al am ap ba ce df es go ma mg ms mt pa pb pe pi pr rj rn ro rr rs sc se sp to"
set "PEDIDOS=%*"
if not defined PEDIDOS set "PEDIDOS=%TODOS%"

for %%N in (%PEDIDOS%) do (
  echo  %TODOS%  | findstr /i /c:" %%N " >nul || goto :desconhecido
)

rem dentro de um clone do codigo, a base e a pasta acima dele; baixado sozinho, e .\leis-abertas
for %%I in ("%CD%") do set "ATUAL=%%~nxI"
set "BASE=%CD%\leis-abertas"
if /i "%ATUAL%"=="leis-abertas" set "BASE=%CD%"
if exist "%~dp0repositorios.py" for %%I in ("%~dp0..\..") do set "BASE=%%~fI"
if not exist "%BASE%" mkdir "%BASE%"

set "FALHAS="
call :clonar leis-abertas
for %%N in (%PEDIDOS%) do call :clonar legislacao-%%N
if defined FALHAS (
  echo Falharam:%FALHAS%
  exit /b 1
)
exit /b 0

:clonar
if exist "%BASE%\%1\README.md" (
  echo %1: ja clonado
  exit /b 0
)
git clone -c core.longpaths=true https://github.com/leis-abertas/%1 "%BASE%\%1" || set "FALHAS=%FALHAS% %1"
exit /b 0

:desconhecido
echo Repositorio desconhecido. Use: %TODOS%
exit /b 2
