@echo off
rem Puts a "PC Health Check" shortcut with the logo on your Desktop.
rem Double-click this file once. Running it again replaces the shortcut.
rem To remove the shortcut, delete the file from the Desktop.
rem It changes no setting and only writes that one file.
rem PCHEALTH_SHORTCUT_DIR is used by the tests only: it names a folder to
rem write the shortcut into instead of the Desktop.
setlocal
set "HERE=%~dp0"
rem The built program is used when it exists; otherwise the project's Python.
if exist "%HERE%dist\PC Health Check\PC Health Check.exe" goto :make
if not exist "%HERE%.venv\Scripts\pythonw.exe" goto :setup
:make
rem Windows PowerShell by its full path, from the system's own folder, so
rem a program of the same name in the current folder is never run.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%HERE%Create Desktop Shortcut.ps1"
exit /b %errorlevel%

:setup
echo PC Health Check is not set up yet, so no shortcut was made.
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
