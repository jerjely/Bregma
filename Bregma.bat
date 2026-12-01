@echo off
REM Bregma - starter for Windows.
setlocal

set "REPO_DIR=%~dp0"
set "ENV_NAME=bregma"
if "%BREGMA_ATLAS%"=="" set "BREGMA_ATLAS=allen_mouse_25um"

set "CONDA_BAT="
for %%P in (
  "%USERPROFILE%\miniconda3\condabin\conda.bat"
  "%USERPROFILE%\anaconda3\condabin\conda.bat"
  "%USERPROFILE%\miniforge3\condabin\conda.bat"
  "C:\ProgramData\miniconda3\condabin\conda.bat"
  "C:\ProgramData\Anaconda3\condabin\conda.bat"
) do if exist %%P set "CONDA_BAT=%%~P"

if "%CONDA_BAT%"=="" (
  echo   Miniconda not found. Run installers\install_windows.bat first.
  pause
  exit /b 1
)

call "%CONDA_BAT%" activate %ENV_NAME% || (
  echo   The '%ENV_NAME%' environment is missing. Run the installer first.
  pause
  exit /b 1
)

cd /d "%REPO_DIR%"
python -m bregma --atlas %BREGMA_ATLAS%
