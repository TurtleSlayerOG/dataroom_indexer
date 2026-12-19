@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo === DataRoomIndexer Windows build ===
echo Working directory: %CD%

set "SKIP_TESSERACT=0"
:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--skip-tesseract" set "SKIP_TESSERACT=1"
shift
goto parse_args
:args_done

REM Prefer python on PATH. Fall back to the Windows py launcher (py -3, then py).
set "PY_CMD="
where python >nul 2>&1 && set "PY_CMD=python"
if not defined PY_CMD where py >nul 2>&1 && py -3 -c "import sys" >nul 2>&1 && set "PY_CMD=py -3"
if not defined PY_CMD where py >nul 2>&1 && set "PY_CMD=py"
if not defined PY_CMD (
  echo ERROR: python not found on PATH. Install Python 3.11+ and retry.
  echo Tried: python, py -3, py
  exit /b 1
)
echo Using %PY_CMD%

if not exist "app.py" (
  echo ERROR: app.py not found. Run this script from the dataroom_indexer folder.
  exit /b 1
)
if not exist "indexer.py" (
  echo ERROR: indexer.py not found.
  exit /b 1
)
if not exist "dataroom_indexer.spec" (
  echo ERROR: dataroom_indexer.spec not found.
  exit /b 1
)
if not exist "requirements-full.txt" (
  echo ERROR: requirements-full.txt not found.
  exit /b 1
)

echo Creating .build_venv ...
if "%PY_CMD%"=="py -3" (
  py -3 -m venv .build_venv
) else (
  call %PY_CMD% -m venv .build_venv
)
if errorlevel 1 (
  echo ERROR: failed to create .build_venv
  exit /b 1
)

call .build_venv\Scripts\activate.bat
if errorlevel 1 (
  echo ERROR: failed to activate .build_venv
  exit /b 1
)

echo Installing requirements-full.txt and pyinstaller ...
python -m pip install --upgrade pip
python -m pip install -r requirements-full.txt pyinstaller
if errorlevel 1 (
  echo ERROR: pip install failed
  exit /b 1
)

echo Checking bundled Python packages ...
python -c "import pymupdf, fitz, pytesseract, PIL, openpyxl, docx, pptx, pdfplumber, pypdf"
if errorlevel 1 (
  echo ERROR: requirements-full.txt did not install PyMuPDF and the other full extras.
  exit /b 1
)

if "%SKIP_TESSERACT%"=="1" (
  echo Skipping Tesseract staging because --skip-tesseract was set.
  goto after_tesseract
)
if exist "vendor\tesseract\tesseract.exe" (
  echo Using existing vendor\tesseract
  goto after_tesseract
)
set "TESS_SRC="
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "TESS_SRC=%ProgramFiles%\Tesseract-OCR"
if not defined TESS_SRC if exist "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" set "TESS_SRC=%ProgramFiles(x86)%\Tesseract-OCR"
if not defined TESS_SRC if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESS_SRC=%LOCALAPPDATA%\Programs\Tesseract-OCR"
if not defined TESS_SRC (
  echo Tesseract is not installed on this build machine. The exe will still build without a bundled OCR engine.
  goto after_tesseract
)
echo Staging portable Tesseract from %TESS_SRC%
if not exist "vendor\tesseract" mkdir "vendor\tesseract"
copy /Y "%TESS_SRC%\tesseract.exe" "vendor\tesseract\" >nul
copy /Y "%TESS_SRC%\*.dll" "vendor\tesseract\" >nul
if exist "%TESS_SRC%\tessdata\eng.traineddata" (
  if not exist "vendor\tesseract\tessdata" mkdir "vendor\tesseract\tessdata"
  copy /Y "%TESS_SRC%\tessdata\eng.traineddata" "vendor\tesseract\tessdata\" >nul
)
:after_tesseract

echo Running PyInstaller ...
pyinstaller --clean dataroom_indexer.spec
if errorlevel 1 (
  echo ERROR: PyInstaller build failed
  exit /b 1
)

if exist "vendor\tesseract\tesseract.exe" (
  if exist "dist\tesseract" rmdir /S /Q "dist\tesseract"
  mkdir "dist\tesseract"
  xcopy /E /I /Y "vendor\tesseract" "dist\tesseract" >nul
)

if exist "dist\DataRoomIndexer.exe" (
  echo.
  echo SUCCESS: dist\DataRoomIndexer.exe
  echo Double-click that file to launch the local browser app.
  echo The app is offline and does not check for updates.
  if exist "dist\tesseract\tesseract.exe" echo Bundled Tesseract is in dist\tesseract
  exit /b 0
) else (
  echo ERROR: dist\DataRoomIndexer.exe was not created.
  exit /b 1
)
