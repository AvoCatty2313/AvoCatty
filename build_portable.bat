@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Document Control Center - Portable EXE Builder

echo ==================================================
echo       DOCUMENT CONTROL CENTER - WINDOWS BUILD
echo ==================================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python Launcher not found. Install Python 3.12 x64.
  pause
  exit /b 1
)

py -3.12 -c "import struct; assert struct.calcsize('P')*8 == 64" >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python 3.12 x64 is required.
  pause
  exit /b 1
)

if not exist .venv (
  echo [1/5] Creating virtual environment...
  py -3.12 -m venv .venv
)
call .venv\Scripts\activate.bat
if errorlevel 1 (
  echo ERROR: Could not activate virtual environment.
  pause
  exit /b 1
)

echo [2/5] Updating build tools...
python -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :failed

echo [3/5] Installing application dependencies...
pip install -r requirements.txt
if errorlevel 1 goto :failed

echo [4/5] Running automated tests...
python -m unittest discover -s tests -v
if errorlevel 1 goto :failed

echo [5/6] Downloading OCR language packs (Ukrainian, Russian, English)...
python ocr\download_languages.py
if errorlevel 1 goto :failed

echo [6/6] Building portable application folder...
pyinstaller --noconfirm --clean --windowed --onedir ^
  --name DocumentControlCenter ^
  --add-data "ocr\tessdata;ocr\tessdata" ^
  --collect-all PySide6 ^
  --collect-all fitz ^
  --collect-all pymupdf ^
  --collect-all py7zr ^
  --collect-all rarfile ^
  --hidden-import=pytesseract ^
  --hidden-import=openpyxl ^
  --hidden-import=docx ^
  main.py
if errorlevel 1 goto :failed

if not exist dist\DocumentControlCenter\DocumentControlCenter.exe (
  echo ERROR: EXE was not created.
  goto :failed
)

if not exist dist\DocumentControlCenter\data mkdir dist\DocumentControlCenter\data
(
  echo Document Control Center portable build
  echo Developer: AvoCatty
  echo.
  echo Launch: DocumentControlCenter.exe
  echo Data index: %%LOCALAPPDATA%%\DocumentControlCenter
  echo OCR: Tesseract engine must be installed; ukr/rus/eng language data is bundled.
  echo RAR: compatible UnRAR backend may be required.
) > dist\DocumentControlCenter\README_PORTABLE.txt

echo.
echo ==================================================
echo BUILD SUCCESSFUL
echo Portable app:
echo %CD%\dist\DocumentControlCenter\
echo EXE:
echo %CD%\dist\DocumentControlCenter\DocumentControlCenter.exe
echo.
echo Copy the ENTIRE DocumentControlCenter folder to a USB drive
echo or another PC. Do not copy only the EXE.
echo ==================================================
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Review the error output above.
pause
exit /b 1
