@echo off
REM Islerim.exe olusturur. Python ve PyInstaller gerekir.
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name Islerim --icon "%~dp0islerim.ico" --add-data "%~dp0islerim.ico;." --add-data "%~dp0arayuz.html;." --add-data "%~dp0moduller.js;." --distpath . --workpath "%TEMP%\islerim_build" --specpath "%TEMP%\islerim_build" islerim.pyw
