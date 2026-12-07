@echo off
rem Start spraaktekst met spraaktekst.ini uit deze map. Extra opties (bijv. --eenmalig) worden doorgegeven.
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m spraaktekst %*
) else (
    python -m spraaktekst %*
)
exit /b %errorlevel%
