@echo off
rem Opens PC Health Check. Double-click this file.
rem It starts the built program (dist folder) when it exists and was built
rem from the current source; otherwise it uses the project's own environment
rem (.venv) next to this file, so an out-of-date build is not started while
rem the source can start. A copy with no working environment beside it starts
rem the built program; the set-up message shows only when there is no build.
rem Either way the window has no console, and this file then ends. It never
rem builds, sends nothing anywhere, changes no setting and adds nothing to
rem startup.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%.venv\Scripts\python.exe"
set "PYW=%HERE%.venv\Scripts\pythonw.exe"
set "EXE=%HERE%dist\PC Health Check\PC Health Check.exe"
rem PCHEALTH_LAUNCHER_WAIT is used by the tests only: it makes this file
rem wait for the program so its exit code can be read.
set "WAIT="
if defined PCHEALTH_LAUNCHER_WAIT set "WAIT=/wait"
if not exist "%EXE%" goto :source
if not exist "%PY%" goto :built
rem The check compares the build's stamp with the source and prints one
rem line, kept silent here. Only "stale" (exactly 1) means the source; any
rem other answer, such as an interpreter that cannot start, means the build.
"%PY%" -I "%HERE%build_program.py" --check >nul 2>nul
if errorlevel 2 goto :built
if errorlevel 1 goto :source

:built
rem A start that works leaves the error level as it was, so "(call )" sets
rem it to 0 first. The exit code is then 0, the program's own code when
rem waiting, or start's own code when it fails; never an earlier answer.
(call )
start "" %WAIT% "%EXE%"
exit /b %errorlevel%

:source
if not exist "%PYW%" goto :nosource
if not exist "%PY%" goto :nosource
rem -I (isolated mode) keeps the caller's folder and PYTHON* settings out
rem of the module search path, so a stray pchealth.py there is never run.
"%PY%" -I -c "import importlib.util as u,sys;sys.exit(0 if u.find_spec('pchealth') and u.find_spec('PySide6') else 1)" >nul 2>nul
if errorlevel 1 goto :nosource
rem Cleared for the same reason as before the built program's start.
(call )
start "" %WAIT% "%PYW%" -I -m pchealth
exit /b %errorlevel%

:nosource
rem An older built program is better than none.
if exist "%EXE%" goto :built

:setup
echo PC Health Check is not set up yet.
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
