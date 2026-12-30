@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."

echo [1/3] DrAvanLabManager-Ogrenci.exe derleniyor...
.\venv\Scripts\pyinstaller.exe ^
  --noconfirm --onefile --noconsole ^
  --name DrAvanLabManager-Ogrenci ^
  --paths . ^
  --hidden-import PIL.ImageTk ^
  student_agent\agent.py

if errorlevel 1 (
  echo HATA: DrAvanLabManager-Ogrenci.exe derlenemedi!
  exit /b 1
)

echo [2/3] DrAvanLabManager-Ogretmen.exe (Sistem Tepsisi, konsolsuz) derleniyor...
.\venv\Scripts\pyinstaller.exe ^
  --noconfirm --onefile --noconsole ^
  --name DrAvanLabManager-Ogretmen ^
  --paths . ^
  --add-data "teacher_server\static;teacher_server\static" ^
  --hidden-import pystray._win32 ^
  --hidden-import uvicorn.logging ^
  --hidden-import uvicorn.loops ^
  --hidden-import uvicorn.loops.auto ^
  --hidden-import uvicorn.protocols ^
  --hidden-import uvicorn.protocols.http ^
  --hidden-import uvicorn.protocols.http.auto ^
  --hidden-import uvicorn.protocols.websockets ^
  --hidden-import uvicorn.protocols.websockets.auto ^
  --hidden-import uvicorn.lifespan ^
  --hidden-import uvicorn.lifespan.on ^
  --hidden-import websockets ^
  --hidden-import multipart ^
  deploy\teacher_launcher.py

if errorlevel 1 (
  echo HATA: DrAvanLabManager-Ogretmen.exe derlenemedi!
  exit /b 1
)

echo [3/3] Hazir dagitim klasoru (release\) olusturuluyor...
if not exist "release\Ogretmen" mkdir "release\Ogretmen"
if not exist "release\Ogrenci_USB" mkdir "release\Ogrenci_USB"
if not exist "release\Pardus\shared" mkdir "release\Pardus\shared"
if not exist "release\Pardus\student_agent" mkdir "release\Pardus\student_agent"

copy /y "dist\DrAvanLabManager-Ogretmen.exe" "release\Ogretmen\DrAvanLabManager-Ogretmen.exe" >nul
copy /y "deploy\Guvenlik_Duvari_Ac.bat" "release\Ogretmen\Guvenlik_Duvari_Ac.bat" >nul
copy /y "dist\DrAvanLabManager-Ogrenci.exe" "release\Ogrenci_USB\DrAvanLabManager-Ogrenci.exe" >nul
copy /y "deploy\install_student.bat" "release\Ogrenci_USB\install_student.bat" >nul
copy /y "deploy\uninstall_student.bat" "release\Ogrenci_USB\uninstall_student.bat" >nul
copy /y "deploy\KURULUM_REHBERI.md" "release\Ogrenci_USB\KURULUM_REHBERI.md" >nul

copy /y "deploy\install_student_pardus.sh" "release\Pardus\install_student_pardus.sh" >nul
copy /y "shared\*.py" "release\Pardus\shared\" >nul
copy /y "student_agent\*.py" "release\Pardus\student_agent\" >nul

echo.
echo === DERLEME TAMAMLANDI (DrAvanLabManager v3.0) ===
echo  - release\Ogretmen\DrAvanLabManager-Ogretmen.exe
echo  - release\Ogrenci_USB\DrAvanLabManager-Ogrenci.exe
echo  - release\Pardus\install_student_pardus.sh
endlocal
