@echo off
setlocal EnableDelayedExpansion

net session >nul 2>&1
if errorlevel 1 (
  echo Yonetici yetkisi isteniyor...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo ========================================================
echo   DrAvanLabManager v3.0 - OGRENCI BILGISAYARI KURULUMU
echo ========================================================
echo.

set "SRC_DIR=%~dp0"
set "INSTALL_DIR=C:\ProgramData\LabAgent"
set "EXE_SRC=%SRC_DIR%DrAvanLabManager-Ogrenci.exe"

if not exist "%EXE_SRC%" (
  if exist "%SRC_DIR%..\dist\DrAvanLabManager-Ogrenci.exe" (
    set "EXE_SRC=%SRC_DIR%..\dist\DrAvanLabManager-Ogrenci.exe"
  )
)

if not exist "%EXE_SRC%" (
  echo HATA: DrAvanLabManager-Ogrenci.exe bulunamadi!
  echo DrAvanLabManager-Ogrenci.exe dosyasini bu kurulum dosyasinin yanina koyun.
  echo.
  pause
  exit /b 1
)

set "TEACHER_IP="
set "LAB_TOKEN="
if exist "%SRC_DIR%teacher_ip.txt" set /p TEACHER_IP=<"%SRC_DIR%teacher_ip.txt"
if exist "%SRC_DIR%lab_token.txt" set /p LAB_TOKEN=<"%SRC_DIR%lab_token.txt"

if "%TEACHER_IP%"=="" set /p TEACHER_IP="Ogretmen IP [Otomatik bulmak icin bos birakip Enter]: "
if "%TEACHER_IP%"=="" set "TEACHER_IP=auto"

if "%LAB_TOKEN%"=="" set /p LAB_TOKEN="LAB_TOKEN degeri [Ogretmen Panelinden]: "
if "%LAB_TOKEN%"=="" (
  echo HATA: LAB_TOKEN bos olamaz!
  pause
  exit /b 1
)

set /p ROOM_CODE="Sinif / Oda Kodu [Bos birakirsaniz LAB-1 olur]: "
if "%ROOM_CODE%"=="" set "ROOM_CODE=LAB-1"

set /p SEAT_NUM="Masa / Bilgisayar Numarasi [orn. 1, 2, 3... sinirsiz]: "
if "%SEAT_NUM%"=="" set "SEAT_NUM=1"

if %SEAT_NUM% LSS 10 (
  set "PC_NAME=PC-0%SEAT_NUM%"
) else (
  set "PC_NAME=PC-%SEAT_NUM%"
)

if /i "%TEACHER_IP%"=="auto" (
  set "SERVER_URL=auto"
) else (
  set "SERVER_URL=ws://%TEACHER_IP%:8080/ws/agent"
)

echo.
echo [1/5] Eski ajan varsa durduruluyor...
taskkill /f /im LabManager-Ogrenci.exe >nul 2>&1
taskkill /f /im DrAvanLabManager-Ogrenci.exe >nul 2>&1

echo [2/5] Kurulum klasoru hazirlaniyor ve Defender istisnasi ekleniyor...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Add-MpPreference -ExclusionPath '%INSTALL_DIR%' } catch {}" >nul 2>&1

echo [3/5] Ajan kopyalaniyor ve ayar dosyasi yaziliyor [%PC_NAME%]...
copy /y "%EXE_SRC%" "%INSTALL_DIR%\DrAvanLabManager-Ogrenci.exe" >nul
if errorlevel 1 (
  echo HATA: Ajan dosyasi %INSTALL_DIR% konumuna kopyalanamadi!
  pause
  exit /b 1
)

(
  echo {
  echo   "server_url": "%SERVER_URL%",
  echo   "lab_token": "%LAB_TOKEN%",
  echo   "hostname": "%PC_NAME%",
  echo   "seat_number": %SEAT_NUM%,
  echo   "room_code": "%ROOM_CODE%",
  echo   "telemetry_interval_sec": 2.0,
  echo   "reconnect_interval_sec": 5.0
  echo }
) > "%INSTALL_DIR%\config.json"

echo [4/5] Gorev Zamanlayici [Yonetici + Watchdog] kaydediliyor...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a = New-ScheduledTaskAction -Execute '%INSTALL_DIR%\DrAvanLabManager-Ogrenci.exe' -WorkingDirectory '%INSTALL_DIR%'; $t = New-ScheduledTaskTrigger -AtLogOn; $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 0); $p = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Highest; Register-ScheduledTask -TaskName 'LabManagerStudentAgent' -Action $a -Trigger $t -Settings $s -Principal $p -Force" >nul 2>&1

if errorlevel 1 (
  echo Alternatif yontem ile kaydediliyor...
  schtasks /Create /TN "LabManagerStudentAgent" /TR "\"%INSTALL_DIR%\DrAvanLabManager-Ogrenci.exe\"" /SC ONLOGON /RL HIGHEST /F >nul 2>&1
)

echo [5/5] Ajan baslatiliyor...
start "" /D "%INSTALL_DIR%" "%INSTALL_DIR%\DrAvanLabManager-Ogrenci.exe"

echo.
echo ========================================================
echo   KURULUM TAMAMLANDI! [%PC_NAME% -^> %SERVER_URL%]
echo ========================================================
echo   Bu pencereyi kapatabilirsiniz.
echo.
pause
endlocal
