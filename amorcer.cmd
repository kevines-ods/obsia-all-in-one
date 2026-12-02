@echo off
setlocal
chcp 65001 >nul
where py >nul 2>nul
if errorlevel 1 (
  echo ERREUR / ERROR : Python 3 est requis mais n'est pas disponible. — Python 3 is required but is not available.
  echo Installez Python : winget install --id Python.Python.3.12 -e ^(ou https://www.python.org/downloads/windows/^), puis rouvrez le terminal et relancez. — Install Python: winget install --id Python.Python.3.12 -e ^(or https://www.python.org/downloads/windows/^), then reopen the terminal and run again.
  set "CODE=1"
  goto fin
)
py -3 amorcer.py %*
set "CODE=%ERRORLEVEL%"
:fin
rem Lancé par double-clic, la fenêtre se fermerait avant qu'on lise le message.
echo %cmdcmdline% | find /i "/c" >nul && pause
exit /b %CODE%
