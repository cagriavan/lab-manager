# Öğretmen–Öğrenci Laboratuvar Yönetim Sistemi

Yerel ağdaki 30 Windows bilgisayarlı bilgisayar laboratuvarı için canlı izleme, program dağıtımı, ağ trafiği analizi ve sınıf yönetimi sistemi.

## Hızlı Başlangıç (Geliştirme / Test)

1. Sanal ortamı etkinleştirin:
   ```powershell
   .\venv\Scripts\Activate.ps1
   ```
2. Öğretmen sunucusunu başlatın:
   ```powershell
   python -m teacher_server.main
   ```
3. Tarayıcıda açın: `http://localhost:8080`
4. Test için öğrenci ajanını (yeni bir terminalde) başlatın:
   ```powershell
   python -m student_agent.agent
   ```
