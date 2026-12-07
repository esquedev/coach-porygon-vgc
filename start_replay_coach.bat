@echo off
setlocal EnableExtensions

REM ============================================================================
REM Coach Porygon VGC v0.8.0 - Isolated .venv Windows Studio Launcher
REM Plain-text, human-auditable. Never touches system-wide Python packages.
REM ============================================================================
title Coach Porygon VGC v0.8.0 - Replay Coach Studio

cd /d "%~dp0"
if errorlevel 1 (
    echo [ERROR] Could not enter the launcher folder: "%~dp0"
    pause
    exit /b 1
)

REM Force UTF-8 so Studio logs never crash on legacy cp1252 consoles.
chcp 65001 >nul 2>&1
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "PIP_OPTS=--disable-pip-version-check --retries 5 --timeout 60"
set "NoDefaultCurrentDirectoryInExePath=1"
set "STUDIO_VERSION=0.8.0"

setlocal EnableDelayedExpansion

REM 1. Parse CLI arguments safely with shift (handles spaces, colons, IPv6, =values)
set "STUDIO_HOST=127.0.0.1"
set "STUDIO_PORT=8765"
set "STUDIO_DEVICE=auto"
set "PORT_EXPLICIT=0"
set "CHECK_ONLY=0"
set "SERVER_ARGS="
set "NO_BROWSER=0"
set "NO_LLM=0"
if "!COACH_NO_BROWSER!"=="1" set "NO_BROWSER=1"
if "!COACH_NO_LLM!"=="1" set "NO_LLM=1"

:parse_args
if "%~1"=="" goto :args_done
set "ARG=%~1"
if /i "!ARG!"=="-h" goto :show_help
if /i "!ARG!"=="--help" goto :show_help
if /i "!ARG!"=="--no-browser" (
    set "NO_BROWSER=1"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--no-llm" (
    set "NO_LLM=1"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--check" (
    set "CHECK_ONLY=1"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--host" (
    if "%~2"=="" goto :err_host_missing
    set "STUDIO_HOST=%~2"
    shift
    shift
    goto :parse_args
)
if /i "!ARG:~0,7!"=="--host=" (
    set "STUDIO_HOST=!ARG:~7!"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--port" (
    if "%~2"=="" goto :err_port_missing
    set "STUDIO_PORT=%~2"
    set "PORT_EXPLICIT=1"
    shift
    shift
    goto :parse_args
)
if /i "!ARG:~0,7!"=="--port=" (
    set "STUDIO_PORT=!ARG:~7!"
    set "PORT_EXPLICIT=1"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--device" (
    if "%~2"=="" goto :err_device_missing
    set "STUDIO_DEVICE=%~2"
    set "SERVER_ARGS=!SERVER_ARGS! --device %~2"
    shift
    shift
    goto :parse_args
)
if /i "!ARG:~0,9!"=="--device=" (
    set "STUDIO_DEVICE=!ARG:~9!"
    set "SERVER_ARGS=!SERVER_ARGS! --device !STUDIO_DEVICE!"
    shift
    goto :parse_args
)
if /i "!ARG!"=="--model" (
    if "%~2"=="" goto :err_model_missing
    set "COACH_PORYGON_LLM_MODEL=%~2"
    shift
    shift
    goto :parse_args
)
if /i "!ARG:~0,8!"=="--model=" (
    set "COACH_PORYGON_LLM_MODEL=!ARG:~8!"
    shift
    goto :parse_args
)
set "SERVER_ARGS=!SERVER_ARGS! %1"
shift
goto :parse_args

:args_done
echo.
echo ============================================================================
echo   Coach Porygon VGC v!STUDIO_VERSION! - Replay Coach Studio (Windows Launcher)
echo ============================================================================
echo.

REM 0. Sanity: must run from the extracted project folder (not from inside a zip preview)
if not exist "requirements.txt" goto :err_extract
if not exist "apps\replay_coach\server.py" goto :err_extract
if not exist "apps\replay_coach\launcher_cli.py" goto :err_extract

REM 2. Locate a 64-bit Python 3.10+ (prefers 3.12 / 3.11 which have the widest PyTorch wheel support)
call :find_python
if not defined PY_CMD goto :err_python

REM Validate --host / --port / --device cleanly via stdlib helper
!PY_CMD! -m apps.replay_coach.launcher_cli validate-args --host "!STUDIO_HOST!" --port "!STUDIO_PORT!" --device "!STUDIO_DEVICE!"
if errorlevel 1 (
    pause
    exit /b 1
)

REM 3. Create the virtual environment if missing, or recreate it if broken / WSL-created / 32-bit / outdated
if exist ".venv" (
    if not exist ".venv\Scripts\python.exe" (
        echo [WARN] The existing .venv has no Windows Scripts\python.exe - recreating it...
        rmdir /s /q ".venv"
    ) else (
        ".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >nul 2>&1
        if errorlevel 1 (
            echo [WARN] The existing .venv is broken, 32-bit, or outdated - recreating it...
            rmdir /s /q ".venv"
        )
    )
)
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating isolated Python virtual environment .venv using !PY_CMD! ...
    !PY_CMD! -m venv .venv
    if errorlevel 1 goto :err_venv
    if not exist ".venv\Scripts\python.exe" goto :err_venv
) else (
    echo [1/4] Isolated virtual environment .venv found.
)

REM 4. Explicitly activate the isolated .venv for all subsequent commands
if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
)
set "VENV_PY=.venv\Scripts\python.exe"
set "PIP_REQUIRE_VIRTUALENV=1"
echo [2/4] Activated virtual environment: .venv

REM 5. Verify requirements.txt SHA-256 stamp (.venv\.requirements.sha256) + core imports (torch, duckdb, py_mini_racer)
set "NEED_INSTALL=0"
"%VENV_PY%" -m apps.replay_coach.launcher_cli req-hash --req requirements.txt --stamp .venv/.requirements.sha256 >nul 2>&1
if errorlevel 1 set "NEED_INSTALL=1"

if "!NEED_INSTALL!"=="0" (
    "%VENV_PY%" -m apps.replay_coach.launcher_cli verify-imports >nul 2>&1
    if errorlevel 1 set "NEED_INSTALL=1"
)

REM Detect a WORKING NVIDIA driver (system paths first, then PATH only; skip when --device cpu)
set "NVSMI="
set "HAS_NVIDIA=0"
set "DRIVER_VER=unknown"
if /i not "!STUDIO_DEVICE!"=="cpu" (
    if exist "%SystemRoot%\System32\nvidia-smi.exe" set "NVSMI=%SystemRoot%\System32\nvidia-smi.exe"
    if not defined NVSMI if exist "%ProgramFiles%\NVIDIA Corporation\NVSMI\nvidia-smi.exe" set "NVSMI=%ProgramFiles%\NVIDIA Corporation\NVSMI\nvidia-smi.exe"
    if not defined NVSMI for /f "usebackq delims=" %%P in (`where $PATH:nvidia-smi 2^>nul`) do if not defined NVSMI set "NVSMI=%%P"
)
if defined NVSMI (
    "%NVSMI%" -L >nul 2>&1
    if not errorlevel 1 set "HAS_NVIDIA=1"
)
if "!HAS_NVIDIA!"=="1" (
    for /f "usebackq delims=" %%D in (`"%NVSMI%" --query-gpu=driver_version --format=csv,noheader 2^>nul`) do (
        if not "%%D"=="" set "DRIVER_VER=%%D"
    )
)

REM Self-healing CUDA upgrade (skipped when --device cpu or already attempted for this driver)
set "TRIED_CUDA=0"
if "!NEED_INSTALL!"=="0" if "!HAS_NVIDIA!"=="1" (
    call :torch_cuda_ok
    if errorlevel 1 (
        set "PREV_MARK="
        if exist ".venv\.cuda_attempt" set /p PREV_MARK=<".venv\.cuda_attempt"
        if not "!PREV_MARK!"=="!DRIVER_VER!" (
            echo [3/4] NVIDIA GPU driver !DRIVER_VER! detected, replacing CPU-only PyTorch in .venv with CUDA PyTorch...
            call :install_cuda_torch
        ) else (
            echo [WARN] NVIDIA GPU found but no compatible CUDA PyTorch wheel for driver !DRIVER_VER! - running on CPU.
        )
    )
)

if "!NEED_INSTALL!"=="1" (
    echo [3/4] Syncing runtime dependencies into .venv - first-time setup may take a few minutes...
    "%VENV_PY%" -m pip install %PIP_OPTS% --upgrade pip
    if "!HAS_NVIDIA!"=="1" (
        echo       NVIDIA GPU detected ^(driver !DRIVER_VER!^) - installing CUDA PyTorch wheel...
        call :install_cuda_torch
    ) else (
        echo       Installing standard CPU PyTorch...
    )

    "%VENV_PY%" -m pip install %PIP_OPTS% -r requirements.txt
    if errorlevel 1 goto :err_deps

    if "!HAS_NVIDIA!"=="1" if "!TRIED_CUDA!"=="0" (
        call :torch_cuda_ok
        if errorlevel 1 call :install_cuda_torch
    )

    "%VENV_PY%" -m apps.replay_coach.launcher_cli verify-imports >nul 2>&1
    if errorlevel 1 goto :err_deps
    "%VENV_PY%" -m apps.replay_coach.launcher_cli req-hash --req requirements.txt --stamp .venv/.requirements.sha256 --write
    echo       Dependencies synced and verified inside .venv.
) else (
    echo [3/4] All .venv dependencies verified - PyTorch, DuckDB, SciPy, NumPy, MiniRacer.
)

REM 6. Auto-ensure Local LLM (Ollama + default model) without blocking launch or spawning on --check / remote URL
set "LLM_STATUS_SUMMARY=Disabled (--no-llm) -> Witness Engine"
if not "!NO_LLM!"=="1" call :ensure_local_llm

REM 7. Smart port probe (re-attaches to running Studio even on a hopped port to prevent DuckDB lock collisions)
set "PROBE_KIND=FREE"
set "PROBE_PORT=!STUDIO_PORT!"
for /f "usebackq tokens=1,2 delims=:" %%K in (`"%VENV_PY%" -m apps.replay_coach.launcher_cli probe-port --host "!STUDIO_HOST!" --port "!STUDIO_PORT!" --explicit "!PORT_EXPLICIT!"`) do (
    set "PROBE_KIND=%%K"
    set "PROBE_PORT=%%L"
)

if "!PROBE_KIND!"=="ALREADY_RUNNING" (
    set "STUDIO_PORT=!PROBE_PORT!"
) else if "!PROBE_KIND!"=="HOP" if "!CHECK_ONLY!"=="0" (
    echo [INFO] Port !STUDIO_PORT! is occupied by another application - switching to free port !PROBE_PORT!.
    set "STUDIO_PORT=!PROBE_PORT!"
)

set "STUDIO_URL=http://!STUDIO_HOST!:!STUDIO_PORT!/"
for /f "usebackq delims=" %%U in (`"%VENV_PY%" -m apps.replay_coach.launcher_cli format-url --host "!STUDIO_HOST!" --port "!STUDIO_PORT!"`) do set "STUDIO_URL=%%U"

set "HW_SUMMARY=CPU Mode"
for /f "usebackq delims=" %%H in (`"%VENV_PY%" -m apps.replay_coach.launcher_cli hw-summary --device "!STUDIO_DEVICE!"`) do set "HW_SUMMARY=%%H"

echo.
echo ----------------------------------------------------------------------------
echo   Studio Version : v!STUDIO_VERSION! (Reg M-D / Reg M-C)
echo   Compute Engine : !HW_SUMMARY!
echo   Coach LLM      : !LLM_STATUS_SUMMARY!
echo   Studio URL     : !STUDIO_URL!
echo ----------------------------------------------------------------------------
echo.

if "!CHECK_ONLY!"=="1" (
    echo [CHECK] Preflight diagnostics passed cleanly.
    exit /b 0
)

if "!PROBE_KIND!"=="ALREADY_RUNNING" (
    echo [INFO] Coach Porygon VGC Studio is already running at !STUDIO_URL!
    if not "!NO_BROWSER!"=="1" (
        "%VENV_PY%" -m apps.replay_coach.launcher_cli open-browser --url "!STUDIO_URL!" >nul 2>&1
    )
    exit /b 0
)

if "!PROBE_KIND!"=="BUSY" (
    echo [ERROR] Port !STUDIO_PORT! is already in use. Retry with: start_replay_coach.bat --port 9000
    pause
    exit /b 1
)

REM 8. Boot the Replay Coach Studio HTTP/SSE server and safely open the browser
set "PYTHONPATH=src;."
echo [4/4] Starting Replay Coach Studio at !STUDIO_URL!
echo       Press Ctrl+C in this window to stop the server.
echo.

if not "!NO_BROWSER!"=="1" (
    start "" /b "%VENV_PY%" -m apps.replay_coach.launcher_cli open-browser --url "!STUDIO_URL!" --wait-seconds 30 >nul 2>&1
)
"%VENV_PY%" -m apps.replay_coach.server --host "!STUDIO_HOST!" --port "!STUDIO_PORT!" !SERVER_ARGS!
set "RC=!ERRORLEVEL!"
if "!RC!"=="0" exit /b 0
if "!RC!"=="-1073741510" exit /b 0
if "!RC!"=="130" exit /b 0
echo.
echo [ERROR] Replay Coach Studio exited unexpectedly - code !RC!.
echo         If the port is busy, retry with another one: start_replay_coach.bat --port 9000
pause
exit /b !RC!

REM ----------------------------------------------------------------------------
REM Subroutines
REM ----------------------------------------------------------------------------
:show_help
echo Coach Porygon VGC v0.8.0 - Replay Coach Studio Launcher (Windows)
echo.
echo Usage:
echo   start_replay_coach.bat [OPTIONS]
echo.
echo Options:
echo   --host ^<addr^>       Bind address (default: 127.0.0.1)
echo   --port ^<1-65535^>    Bind port (default: 8765; auto-hops 8766..8775 if busy)
echo   --device ^<mode^>     Compute backend: auto ^| cuda ^| cpu (default: auto)
echo   --model ^<name^>      Preferred local Ollama model (default: qwen2.5:3b-instruct)
echo   --no-llm            Skip Ollama startup/probe and use Witness fallback
echo   --no-browser        Do not open a browser window automatically
echo   --check             Run Python/CUDA/DuckDB/MiniRacer/Ollama preflight check and exit
echo   -h, --help          Show this help message and exit
echo.
echo Environment Variables:
echo   COACH_PORYGON_LLM_URL        Ollama / OpenAI-compatible endpoint (default: http://127.0.0.1:11434)
echo   COACH_PORYGON_LLM_MODEL      Default local LLM model name
echo   COACH_PORYGON_DATABASE_PATH  Override persistent DuckDB path (default: data\replay_coach_ots.duckdb)
echo   COACH_NO_LLM=1               Same as --no-llm
echo   COACH_NO_BROWSER=1           Same as --no-browser
exit /b 0

:find_python
set "PY_CMD="
for %%V in (3.12 3.11 3.13 3.10) do (
    if not defined PY_CMD (
        py -%%V -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >nul 2>&1
        if not errorlevel 1 set "PY_CMD=py -%%V"
    )
)
if not defined PY_CMD (
    py -3 -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    python -c "import sys; sys.exit(0 if (sys.version_info >= (3, 10) and sys.maxsize > 2**32) else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)
exit /b 0

:torch_cuda_ok
"%VENV_PY%" -m apps.replay_coach.launcher_cli torch-cuda-ok >nul 2>&1
exit /b %ERRORLEVEL%

:ensure_local_llm
set "LLM_URL=%COACH_PORYGON_LLM_URL%"
if not defined LLM_URL set "LLM_URL=http://127.0.0.1:11434"
set "LLM_EXPLICIT_MODEL=%COACH_PORYGON_LLM_MODEL%"
set "LLM_MODEL=%COACH_PORYGON_LLM_MODEL%"
if not defined LLM_MODEL set "LLM_MODEL=qwen2.5:3b-instruct"
set "OLLAMA_EXE="
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not defined OLLAMA_EXE for /f "usebackq delims=" %%P in (`where $PATH:ollama 2^>nul`) do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%P"

set "LLM_IS_LOCAL=0"
"%VENV_PY%" -m apps.replay_coach.launcher_cli llm-probe --url "!LLM_URL!" --action is-loopback >nul 2>&1
if not errorlevel 1 set "LLM_IS_LOCAL=1"

set "LLM_UP=0"
"%VENV_PY%" -m apps.replay_coach.launcher_cli llm-probe --url "!LLM_URL!" --action ping >nul 2>&1
if not errorlevel 1 (
    set "LLM_UP=1"
) else if "!CHECK_ONLY!"=="0" if "!LLM_IS_LOCAL!"=="1" if defined OLLAMA_EXE (
    echo [LLM] Starting local Ollama daemon...
    start "" /b "!OLLAMA_EXE!" serve >nul 2>&1
    "%VENV_PY%" -m apps.replay_coach.launcher_cli llm-probe --url "!LLM_URL!" --action ping --wait-seconds 8 >nul 2>&1
    if not errorlevel 1 set "LLM_UP=1"
) else if "!LLM_IS_LOCAL!"=="1" if not defined OLLAMA_EXE (
    echo [LLM] Ollama not found ^(optional^). Install via: winget install Ollama.Ollama
)

if "!LLM_UP!"=="1" (
    "%VENV_PY%" -m apps.replay_coach.launcher_cli llm-probe --url "!LLM_URL!" --model "!LLM_MODEL!" --explicit-model "!LLM_EXPLICIT_MODEL!" --action has-model >nul 2>&1
    if errorlevel 1 (
        if "!CHECK_ONLY!"=="0" if "!LLM_IS_LOCAL!"=="1" if defined OLLAMA_EXE (
            echo [LLM] Pulling !LLM_MODEL! once for local VGC commentary...
            "!OLLAMA_EXE!" pull "!LLM_MODEL!"
            if errorlevel 1 echo [WARN] Could not pull !LLM_MODEL! - Studio will use deterministic witness fallback.
        )
    )
    set "LLM_STATUS_SUMMARY=Offline -> Deterministic Witness Fallback"
    for /f "usebackq delims=" %%M in (`"%VENV_PY%" -m apps.replay_coach.launcher_cli llm-probe --url "!LLM_URL!" --model "!LLM_MODEL!" --explicit-model "!LLM_EXPLICIT_MODEL!" --action summary 2^>nul`) do set "LLM_STATUS_SUMMARY=%%M"
) else (
    set "LLM_STATUS_SUMMARY=Offline -> Deterministic Witness Fallback"
)
exit /b 0

:install_cuda_torch
REM NEVER uninstall first: pip downloads before it replaces, so an offline/failed attempt keeps the working torch.
set "TRIED_CUDA=1"
set "CUDA_TAGS=cu128 cu126 cu124 cu121"
for /f "usebackq delims=" %%T in (`"%VENV_PY%" -m apps.replay_coach.launcher_cli pick-cuda-tags --driver "!DRIVER_VER!" 2^>nul`) do set "CUDA_TAGS=%%T"
for %%U in (!CUDA_TAGS!) do (
    call :torch_cuda_ok
    if errorlevel 1 (
        echo       Trying official PyTorch CUDA wheel index %%U ...
        "%VENV_PY%" -m pip install %PIP_OPTS% --upgrade --force-reinstall --no-cache-dir torch --index-url https://download.pytorch.org/whl/%%U
    )
)
call :torch_cuda_ok
if errorlevel 1 (
    echo [WARN] No compatible CUDA PyTorch wheel could be installed - keeping the CPU PyTorch build.
    "%VENV_PY%" -c "import torch" >nul 2>&1
    if errorlevel 1 "%VENV_PY%" -m pip install %PIP_OPTS% torch
)
>".venv\.cuda_attempt" echo(!DRIVER_VER!
exit /b 0

REM ----------------------------------------------------------------------------
REM Error exits (always pause so a double-clicked window never vanishes)
REM ----------------------------------------------------------------------------
:err_host_missing
echo [ERROR] Invalid --host ^(missing value^).
pause
exit /b 1

:err_port_missing
echo [ERROR] Invalid --port ^(missing value^).
pause
exit /b 1

:err_device_missing
echo [ERROR] Invalid --device ^(missing value^).
pause
exit /b 1

:err_model_missing
echo [ERROR] Invalid --model ^(missing value^).
pause
exit /b 1

:err_extract
echo [ERROR] requirements.txt / apps\replay_coach was not found next to this script.
echo         Extract the FULL release zip first - do not run the .bat from inside the zip preview.
echo.
pause
exit /b 1

:err_python
echo [ERROR] A 64-bit Python 3.10 or higher was not found.
echo.
echo         Install Python 3.12 from https://www.python.org/downloads/
echo         IMPORTANT: tick "Add python.exe to PATH" during installation, then re-run this script.
echo.
pause
exit /b 1

:err_venv
echo [ERROR] Failed to create the .venv virtual environment.
echo         Close any other Studio window using this folder, delete the .venv folder, and retry.
echo.
pause
exit /b 1

:err_deps
echo.
echo [ERROR] Dependency installation failed. Check your internet connection and retry.
echo         If the problem persists, delete the .venv folder and run this script again.
echo.
pause
exit /b 1
