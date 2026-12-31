# DrAvanLabManager

**DrAvanLabManager**, okullardaki bilgisayar laboratuvarları için geliştirilmiş; **Windows** ve **Pardus (Linux)** destekli, ücretsiz, yerel ağda çalışan (internetsiz de çalışabilen) öğretmen–öğrenci bilgisayar yönetim sistemidir.

Docker, karmaşık sunucu kurulumu veya ücretli lisans gerektirmez. Öğretmen bilgisayarında tek bir `.exe` dosyası yerel bir web sunucusu başlatır; öğretmen ister kendi bilgisayarından ister aynı ağdaki bir tablet/telefondan tüm sınıfları canlı olarak yönetebilir.

---

## Hazır Kurulum Dosyalarını İndirme

Python kurmadan doğrudan kullanmak için en güncel sürümü **Releases** sayfasından indirebilirsiniz:

- **[DrAvanLabManager v3.2 — İndirme Sayfası (Releases)](https://github.com/cagriavan/lab-manager/releases/latest)**
  - `DrAvanLabManager-Ogretmen.exe` — Öğretmen / Sunucu uygulaması (Windows, sistem tepsisinde çalışır)
  - `DrAvanLabManager-Ogrenci.exe` — Öğrenci ajanı (Windows)
  - `DrAvanLabManager-v3.2-Dagitim.zip` — Öğretmen, Güvenlik Duvarı betiği, Öğrenci USB kurulum betikleri ve **Pardus/Linux** paketi bir arada

---

## Öne Çıkan Özellikler

### Canlı İzleme ve Uzaktan Kontrol
- **Dinamik Sınıf Oturma Planı:** Sürükle-bırak ile masa düzeni, sınırsız bilgisayar desteği, MAC tabanlı otomatik eşleştirme.
- **Canlı Ekran İzleme & Uzaktan Müdahale:** Tüm sınıfı tek ekranda küçük önizleme olarak izleme, tek tıkla tam ekran büyütme ve uzaktan fare/klavye kontrolü, Full HD ekran görüntüsü alma.
- **Yüksek Performanslı Panel (25+ PC):** Yerinde DOM güncelleme, üst bardan **`⏸ Önizleme / ▶ Önizleme`** ile canlı küçük ekranları duraklatabilme, açık/koyu tema desteği (`☀️ / 🌙`).

### Çoklu Sınıf ve Cihaz Koruması
- **Çoklu Laboratuvar Sekmeleri:** `LAB-1`, `LAB-2`, `ROBOTIK` gibi farklı sınıfları tek bir öğretmen sunucusundan sekmelerle yönetme.
- **🛡️ Korumalı Cihaz Modu:** Akıllı tahta, öğretmen veya sunucu bilgisayarlarını korumalı işaretleyerek toplu kilit, arşivleme, Dersi Bitir, sınav modu, web filtresi ve toplu kapatma komutlarından otomatik hariç tutma.
- **Otomatik Öğretmen IP Keşfi:** Öğretmen bilgisayarının IP adresi değişse bile öğrenci ajanları yerel ağı tarayıp aynı `LAB_TOKEN` ile çalışan sunucuyu birkaç saniyede kendisi bulur.

### Sınıf Yönetimi, Sınav ve İletişim
- **Ekran Kilitleme & Kilitli Başlatma:** Açılışta kilitli başlatma, özel kilit ekranı mesajı ve ağ kesilse bile öğretmen şifresiyle açılan acil kilit açma kısayolu (`Ctrl + Alt + Shift + U`).
- **🎬 Tek Tıkla Dersi Bitir:** Masaüstlerini arşivler, tarayıcıları kapatır, "Bitirdim" sayaçlarını sıfırlar ve ekranları kilitler *(korumalı cihazları atlar)*.
- **Ders İçi Araçlar:** Yoklama (Excel CSV dışa aktarma), görselli/şıkli/açık uçlu canlı Quiz, Geri Sayım Sayacı (süre bitince otomatik kilit seçeneği), Kod/Metin paylaşımı, öğrenci "✅ Bitirdim" sayacı ve "✋ El Kaldır" bildirimi.
- **İletişim ve Dosya Paylaşımı:** Öğrenciyle birebir sohbet, öğretmen kontrollü Sınıf Sohbeti, öğretmen kontrollü **Ortak Klasör**, toplu dosya dağıtımı ve tek tıkla ödev (ZIP) toplama.
- **Ekran Yansıtma:** Öğretmen veya seçili bir öğrencinin ekranını tüm sınıfa canlı yansıtma.

### Ağ, Yazılım, Güvenlik ve Güç Kontrolü
- **Sessiz Yazılım Kurulumu:** `winget`, `.msi`, `.exe`, `.bat`, `.ps1` (Pardus'ta `apt` / `.deb`) ile tüm sınıfa uzaktan sessiz kurulum.
- **Ağ Trafiği ve Uygulama Kontrolü:** Ağı en çok kullanan bilgisayarları ve uygulamaları canlı görme, uzaktan uygulama kapatma, sınav modunda yasaklı uygulama uyarısı / otomatik kapatma.
- **Wi-Fi, Web Filtresi ve USB Kontrolü:** Tüm bilgisayarları tek seferde yeni bir Wi-Fi ağına bağlama, dış interneti kesme (öğretmen bağlantısı açık kalır), web sitesi engelleme, USB depolama kilitleme.
- **Toplu Ses ve Güç Yönetimi:** Toplu ses kapat/aç (`🔇 / 🔊`), Wake-on-LAN ile toplu açma, yeniden başlatma, doğrudan kapatma, 3 modlu ders sonu temizlik/arşivleme ve **Uzaktan Ajan Güncelleme**.

---

## Hızlı Kurulum

### 1. Öğretmen Bilgisayarı (Windows)
1. `Guvenlik_Duvari_Ac.bat` dosyasını bir kez **Yönetici olarak** çalıştırın (TCP `8080` portuna izin verir).
2. `DrAvanLabManager-Ogretmen.exe` dosyasını çalıştırın. Uygulama sistem tepsisinde (saat yanında) arka planda çalışır ve tarayıcıda paneli açar.
3. Varsayılan giriş şifresi: `ogretmen123` *(ilk girişte **⚙️ Ayarlar** bölümünden değiştirmeniz önerilir)*.
4. Aynı ağdaki başka bir bilgisayar, akıllı tahta veya tabletten de `http://<OGRETMEN-IP>:8080` adresine girerek sınıfı yönetebilirsiniz.

### 2. Öğrenci Bilgisayarları (Windows — USB ile)
1. `Ogrenci_USB` klasörünü bir USB belleğe kopyalayın.
2. Öğrenci bilgisayarında `install_student.bat` dosyasını **Yönetici olarak** çalıştırın.
3. Öğretmen panelindeki `LAB_TOKEN` kodunu, sınıf kodunu (örn. `LAB-1`) ve masa numarasını girin. Öğretmen IP'si için `auto` bırakmanız yeterlidir.

### 3. Öğrenci Bilgisayarları (Pardus / Linux)
```bash
cd Pardus
sudo bash install_student_pardus.sh
```

---

## Kaynak Koddan Çalıştırma ve Derleme (Geliştiriciler İçin)

Gereksinimler: **Python 3.12+**

```powershell
# 1. Sanal ortam oluşturun ve bağımlılıkları kurun
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Öğretmen sunucusunu başlatın (http://127.0.0.1:8080)
python -m teacher_server.main

# 3. (Yeni terminalde) Test için öğrenci ajanını başlatın
python -m student_agent.agent
```

Tek dosya `.exe` paketlerini (`release\` klasörüne) yeniden derlemek için:
```bat
deploy\build_all.bat
```

---

## Gizlilik Notu
DrAvanLabManager, öğrenci mahremiyeti ve KVKK ilkeleri gereği **kamera veya mikrofon izleme/dinleme özelliği içermez**; yalnızca sınıf içi ekran, ağ ve ders yönetimi araçları sunar.
