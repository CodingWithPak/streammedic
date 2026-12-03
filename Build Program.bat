@echo off
rem Builds "PC Health Check.exe" into the dist folder, using the project's
rem own environment (.venv) next to this file. It writes only inside this
rem folder (build and dist) and PyInstaller's own cache.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%.venv\Scripts\python.exe"
if not exist "%PY%" goto :setup
"%PY%" -I -c "import importlib.util as u,sys;sys.exit(0 if u.find_spec('PyInstaller') and u.find_spec('PySide6') else 1)" >nul 2>nul
if errorlevel 1 goto :setup
"%PY%" -I "%HERE%build_program.py"
exit /b %errorlevel%

:setup
echo PC Health Check is not set up yet, so it cannot be built.
echo.
echo Open a terminal in this folder and run these two commands once:
echo.
echo     python -m venv .venv
echo     .venv\Scripts\python -m pip install -e ".[dev]"
echo.
echo Then double-click this file again.
echo.
pause
exit /b 1
