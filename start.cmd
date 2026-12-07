@echo off
rem Start spraaktekst met spraaktekst.ini uit deze map. Extra opties (bijv. --eenmalig) worden doorgegeven.
rem Eerst de ingebouwde Python van setup.ps1 (map python), anders een op de pc aanwezige Python.
setlocal
cd /d "%~dp0"
if exist "%~dp0python\python.exe" (
    "%~dp0python\python.exe" -m spraaktekst %*
    goto einde
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m spraaktekst %*
) else (
    python -m spraaktekst %*
)
:einde
exit /b %errorlevel%
