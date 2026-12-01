@echo off
REM Bregma - Windows installer. Double-click to run.
setlocal enabledelayedexpansion

set "REPO_DIR=%~dp0.."
set "ENV_NAME=bregma"
if "%BREGMA_ATLAS%"=="" set "BREGMA_ATLAS=allen_mouse_25um"

echo.
echo   Bregma installer
echo   %REPO_DIR%
echo.

set "CONDA_BAT="
for %%P in (
  "%USERPROFILE%\miniconda3\condabin\conda.bat"
  "%USERPROFILE%\anaconda3\condabin\conda.bat"
  "%USERPROFILE%\miniforge3\condabin\conda.bat"
  "C:\ProgramData\miniconda3\condabin\conda.bat"
  "C:\ProgramData\Anaconda3\condabin\conda.bat"
) do if exist %%P set "CONDA_BAT=%%~P"

if "%CONDA_BAT%"=="" (
  echo   Miniconda was not found. Install it from
  echo     https://repo.anaconda.com/miniconda/Miniconda3-latest-Windows-x86_64.exe
  echo   then run this installer again.
  pause
  exit /b 1
)

call "%CONDA_BAT%" env list | findstr /B /C:"%ENV_NAME% " >nul
if errorlevel 1 (
  echo   Creating the '%ENV_NAME%' environment ...
  call "%CONDA_BAT%" env create -n %ENV_NAME% -f "%REPO_DIR%\environment.yml"
) else (
  echo   Updating the '%ENV_NAME%' environment ...
  call "%CONDA_BAT%" env update -n %ENV_NAME% -f "%REPO_DIR%\environment.yml" --prune
)

call "%CONDA_BAT%" activate %ENV_NAME%
python -m pip install -e "%REPO_DIR%"

echo   Fetching %BREGMA_ATLAS% (first time only) ...
python -c "from brainglobe_atlasapi import BrainGlobeAtlas; a=BrainGlobeAtlas('%BREGMA_ATLAS%'); print('   ready:', a.atlas_name, a.annotation.shape)"

echo.
echo   Done. Launch with Bregma.bat in the repository folder.
pause
