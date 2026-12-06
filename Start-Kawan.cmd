@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto usepython
py -3 app.py --open
goto done
:usepython
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 goto missing
python app.py --open
:done
set "kawan_exit=%errorlevel%"
if not "%kawan_exit%"=="0" pause
exit /b %kawan_exit%
:missing
echo Kawan needs Python 3.10 or newer. Install Python and enable its PATH option, then reopen this launcher.
pause
exit /b 1
