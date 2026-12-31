@echo off
rem Starts the three services, each in its own window, then opens the UI.
rem Close a window (or press Ctrl+C in it) to stop that service.
rem A service whose port already answers is left running and not started again.

setlocal
cd /d "%~dp0"

for %%T in (uv go npm) do (
    where %%T >nul 2>nul || (
        echo %%T was not found on PATH. Install it, then run this file again.
        pause
        exit /b 1
    )
)

if not exist "data\subset\documents.parquet" (
    echo The dataset subset is missing. Run "uv run build-subset" in the ai folder first.
    pause
    exit /b 1
)

call :launch 8000 "AI service (Python)" "uv run --project ai serve"
call :launch 8080 "API (Go)" "go -C api run ./cmd/server"
call :launch 5173 "UI (React)" "npm --prefix web run dev"

echo.
echo Waiting for the UI to come up...
set tries=0
:wait
set /a tries+=1
curl -s -o nul -m 2 http://localhost:5173 && goto ready
if %tries% geq 30 goto slow
timeout /t 1 /nobreak >nul
goto wait

:slow
echo The UI has not answered yet. Check its window for errors.
pause
exit /b 1

:ready
start "" http://localhost:5173
echo.
echo The services are running. The AI service needs a few more seconds
echo to load the index before search works.
endlocal
exit /b 0

rem launch PORT NAME COMMAND: start a service unless its port already answers.
:launch
curl -s -o nul -m 2 http://localhost:%1
if errorlevel 1 goto launch_start
echo %~2 is already running on port %1; left as it is.
exit /b 0
:launch_start
echo Starting %~2 on port %1
start "Enterprise RAG - %~2" cmd /k "%~3"
exit /b 0
