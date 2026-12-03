@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "runner="
set "pyargs="
if exist ".venv\Scripts\python.exe" set "runner=.venv\Scripts\python.exe"
if not defined runner if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "runner=%VIRTUAL_ENV%\Scripts\python.exe"
if defined runner goto check
where py.exe >nul 2>&1
if errorlevel 1 goto usepython
py -3 -c "import sys; sys.exit(sys.version_info[:2] < (3, 10))" >nul 2>&1
if errorlevel 1 goto usepython
set "runner=py"
set "pyargs=-3"
goto check
:usepython
set "runner=python"
:check
"%runner%" %pyargs% -c "import sys; sys.exit(sys.version_info[:2] < (3, 10))" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer is needed. Install Python for Windows and run this launcher again.
  pause
  popd
  exit /b 1
)
set "proxyargs="
if not defined PAGE_MEDIA_PROXY set "proxyargs=--proxy auto"
echo Keep this window open while using Page Media Saver. Ctrl+C stops the server.
"%runner%" %pyargs% app.py --port 8766 --lan --open %proxyargs%
set "result=%errorlevel%"
if not "%result%"=="0" pause
popd
exit /b %result%
