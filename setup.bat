@echo off
rem One-time setup: installs the Python packages the montage maker needs.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo   Python was not found on this computer.
    echo   Please install it first from  https://www.python.org/downloads/
    echo   IMPORTANT: tick "Add python.exe to PATH" during the install.
    echo   Then run this setup.bat again.
    echo.
    pause
    exit /b 1
)

echo Installing required packages (this downloads a few hundred MB, one time)...
python -m pip install --upgrade pip
python -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo.
    echo   Something failed during install. Take a photo of this window and
    echo   send it to the person who gave you this tool.
    echo.
    pause
    exit /b 1
)

echo.
echo   Setup complete! From now on just double-click  run_montage_maker.bat
echo.
pause
