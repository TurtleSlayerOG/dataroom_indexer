@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo === DataRoomIndexer Windows installer ===

set "SKIP_TESSERACT="
:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--skip-tesseract" set "SKIP_TESSERACT=--skip-tesseract"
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

if not exist "requirements-full.txt" (
  echo ERROR: requirements-full.txt not found.
  exit /b 1
)
echo The exe build installs requirements-full.txt so PyMuPDF and Office extras are bundled.

if defined SKIP_TESSERACT (
  call "%~dp0build_windows_exe.bat" --skip-tesseract
) else (
  call "%~dp0build_windows_exe.bat"
)
if errorlevel 1 exit /b 1

if not exist "dist\DataRoomIndexer.exe" (
  echo ERROR: dist\DataRoomIndexer.exe was not created.
  exit /b 1
)

if exist "vendor\tesseract\tesseract.exe" if not exist "dist\tesseract\tesseract.exe" (
  if exist "dist\tesseract" rmdir /S /Q "dist\tesseract"
  mkdir "dist\tesseract"
  xcopy /E /I /Y "vendor\tesseract" "dist\tesseract" >nul
)

call :maybe_sign "dist\DataRoomIndexer.exe"
if errorlevel 1 exit /b 1

set "ISCC="
where ISCC >nul 2>&1 && set "ISCC=ISCC"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo ERROR: Inno Setup compiler ISCC.exe was not found.
  echo Install Inno Setup 6, or add ISCC.exe to PATH, then retry.
  exit /b 1
)

echo Compiling installer\DataRoomIndexer.iss
"%ISCC%" "installer\DataRoomIndexer.iss"
if errorlevel 1 (
  echo ERROR: Inno Setup compile failed.
  exit /b 1
)

if not exist "dist\DataRoomIndexerSetup.exe" (
  echo ERROR: dist\DataRoomIndexerSetup.exe was not created.
  exit /b 1
)

call :maybe_sign "dist\DataRoomIndexerSetup.exe"
if errorlevel 1 exit /b 1

echo.
echo SUCCESS: dist\DataRoomIndexerSetup.exe
echo The installer does not add an update check. The app stays offline.
if exist "vendor\tesseract\tesseract.exe" echo Bundled Tesseract will be installed to {app}\tesseract
exit /b 0

:maybe_sign
set "TARGET=%~1"
if not defined DATAROOM_SIGN_PFX (
  echo No DATAROOM_SIGN_PFX set. Leaving %TARGET% unsigned.
  exit /b 0
)
if not exist "%DATAROOM_SIGN_PFX%" (
  echo ERROR: certificate not found: %DATAROOM_SIGN_PFX%
  exit /b 1
)
set "SIGNTOOL=%DATAROOM_SIGNTOOL%"
if not defined SIGNTOOL call :find_signtool
if "%SIGNTOOL%"=="__MISSING__" set "SIGNTOOL="
if not defined SIGNTOOL (
  echo ERROR: signtool.exe not found. Set DATAROOM_SIGNTOOL to the full path.
  exit /b 1
)
echo Signing %TARGET%
if defined DATAROOM_SIGN_TIMESTAMP (
  "%SIGNTOOL%" sign /fd SHA256 /f "%DATAROOM_SIGN_PFX%" /p "%DATAROOM_SIGN_PASSWORD%" /d "Data Room Indexer" /tr "%DATAROOM_SIGN_TIMESTAMP%" /td SHA256 "%TARGET%"
) else (
  "%SIGNTOOL%" sign /fd SHA256 /f "%DATAROOM_SIGN_PFX%" /p "%DATAROOM_SIGN_PASSWORD%" /d "Data Room Indexer" "%TARGET%"
)
if errorlevel 1 (
  echo ERROR: signtool failed for %TARGET%
  exit /b 1
)
exit /b 0

:find_signtool
setlocal EnableDelayedExpansion
set "FOUND="
where signtool >nul 2>&1 && set "FOUND=signtool"
if not defined FOUND (
  set "KITDIR=%ProgramFiles(x86)%\Windows Kits\10\bin"
  for /f "delims=" %%S in ('dir /b /s "!KITDIR!\*\x64\signtool.exe" 2^>nul') do set "FOUND=%%S"
)
if not defined FOUND (
  set "KITDIR=%ProgramFiles%\Windows Kits\10\bin"
  for /f "delims=" %%S in ('dir /b /s "!KITDIR!\*\x64\signtool.exe" 2^>nul') do set "FOUND=%%S"
)
if not defined FOUND set "FOUND=__MISSING__"
endlocal & set "SIGNTOOL=%FOUND%"
exit /b 0
