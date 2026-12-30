@echo off
setlocal

net session >nul 2>&1
if errorlevel 1 (
  echo Yonetici yetkisi isteniyor...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo ========================================================
echo   DrAvanLabManager - OGRENCI AJANI KALDIRMA
echo ========================================================
echo.

echo [1/3] Gorev Zamanlayici kaydi siliniyor...
schtasks /Delete /TN "LabManagerStudentAgent" /F >nul 2>&1

echo [2/3] Calisan ogrenci ajani durduruluyor...
taskkill /f /im LabManager-Ogrenci.exe >nul 2>&1
taskkill /f /im DrAvanLabManager-Ogrenci.exe >nul 2>&1
timeout /t 2 /nobreak >nul

echo [3/3] C:\ProgramData\LabAgent klasoru temizleniyor...
if exist "C:\ProgramData\LabAgent" rmdir /s /q "C:\ProgramData\LabAgent"

echo.
echo ========================================================
echo   KALDIRMA TAMAMLANDI!
echo ========================================================
echo.
pause
endlocal
