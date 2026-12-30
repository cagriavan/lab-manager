# Lab Manager — 30 Bilgisayarlı Laboratuvar Kurulum Rehberi

## 1. Öğretmen Bilgisayarı Kurulumu
1. `dist\LabManager-Ogretmen.exe` dosyasını öğretmen bilgisayarında bir klasöre (ör. `C:\LabManager\`) kopyalayın.
2. Çift tıklayıp çalıştırın:
   * Ekranda **Ağ IP Adresi**, **Öğretmen Şifresi** (varsayılan: `ogretmen123`) ve **`LAB_TOKEN`** değerleri görünür.
   * Tarayıcı otomatik olarak `http://127.0.0.1:8080` adresinde açılır.
3. **Öneri:** Öğretmen şifresini değiştirmek için oluşan `lab_data\server_config.json` dosyasındaki `"teacher_password"` alanını düzenleyip sunucuyu yeniden başlatabilirsiniz.
4. Windows Güvenlik Duvarı uyarı verirse **"Özel ağlar (Private networks)"** için izin verin (8080 portu).

---

## 2. Kurulum USB Belleği Hazırlama (1 Kez Yapılır)
Boş bir USB belleğin içine şu 4 dosyayı koyun:
1. `dist\LabManager-Ogrenci.exe`
2. `deploy\install_student.bat`
3. `teacher_ip.txt` → İçine sadece öğretmen bilgisayarının yerel IP'sini yazın (ör. `192.168.1.10`)
4. `lab_token.txt` → İçine öğretmen sunucusunda görünen `LAB_TOKEN` değerini yapıştırın

---

## 3. 30 Öğrenci Bilgisayarına Kurulum (Bilgisayar Başına ~15 Saniye)
1. USB belleği öğrenci bilgisayarına takın.
2. `install_student.bat` dosyasına sağ tıklayıp **Yönetici olarak çalıştır** deyin.
3. Sadece **Masa Numarası**nı yazın (`1`, `2`, ... `30`) ve Enter'a basın.
4. Script otomatik olarak:
   * `C:\ProgramData\LabAgent` klasörüne ajanı kopyalar ve Windows Defender istisnası ekler,
   * Bilgisayara `PC-01`..`PC-30` adını ve oturma planı numarasını tanımlar,
   * Windows Görev Zamanlayıcı'ya **Yönetici yetkili + otomatik yeniden başlatmalı (Watchdog)** olarak kaydeder,
   * Ajanı anında başlatır → Öğretmen ekranında hemen görünür!

> **Pilot Test Önerisi:** Önce 2–3 bilgisayarda kurup canlı izleme, program kurma ve yoklamayı test ettikten sonra kalan bilgisayarlara geçin.

---

## 4. İleride Yeni Sürüm Çıktığında (USB Gezmeden Güncelleme)
Yeni `LabManager-Ogrenci.exe` dosyasını öğretmen panelinde **Program Yükle → Depoya Yükle** ile yükleyin, ardından **Güç & Temizlik → Uzaktan Ajan Güncelleme (Self-Update)** butonuna tıklayın. 30 bilgisayar kendini sessizce güncelleyip yeniden başlatacaktır.
