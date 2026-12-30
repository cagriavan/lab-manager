@echo off
setlocal

net session >nul 2>&1
if errorlevel 1 (
  echo Yonetici yetkisi isteniyor...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo ========================================================
echo   LAB MANAGER - OGRETMEN GUVENLIK DUVARI IZINLERI
echo ========================================================
echo.

echo [1/2] TCP 8080 portuna gelen baglanti izni veriliyor...
netsh advfirewall firewall delete rule name="LabManager_TCP_8080" >nul 2>&1
netsh advfirewall firewall add rule name="LabManager_TCP_8080" dir=in action=allow protocol=TCP localport=8080 profile=any >nul

echo [2/2] UDP 48080-48081 otomatik IP kesfine izin veriliyor...
netsh advfirewall firewall delete rule name="LabManager_UDP_Discovery" >nul 2>&1
netsh advfirewall firewall add rule name="LabManager_UDP_Discovery" dir=in action=allow protocol=UDP localport=48080-48081 profile=any >nul

echo.
echo ========================================================
echo   TAMAMLANDI! Agdaki ogrenci bilgisayarlari artik
echo   ogretmen sunucusunu otomatik gorup baglanabilir.
echo ========================================================
echo.
pause
endlocal
