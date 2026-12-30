#!/usr/bin/env bash
# DrAvanLabManager v3.0 - Pardus (Linux) Ogrenci Bilgisayari Kurulum Scripti
set -e

if [ "$EUID" -ne 0 ]; then
  echo "Yonetici (sudo) yetkisi gerekiyor. Lutfen 'sudo bash install_student_pardus.sh' ile calistirin."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/dravan-lab-agent"

echo "========================================================"
echo "  DrAvanLabManager v3.0 - PARDUS OGRENCI KURULUMU"
echo "========================================================"

read -r -p "Ogretmen IP [Otomatik bulmak icin bos birakip Enter]: " TEACHER_IP
TEACHER_IP="${TEACHER_IP:-auto}"

read -r -p "LAB_TOKEN [Ogretmen Panelinden]: " LAB_TOKEN
if [ -z "$LAB_TOKEN" ]; then
  echo "HATA: LAB_TOKEN bos olamaz!"
  exit 1
fi

read -r -p "Sinif / Oda Kodu [Bos birakirsaniz LAB-1]: " ROOM_CODE
ROOM_CODE="${ROOM_CODE:-LAB-1}"

read -r -p "Masa / Bilgisayar Numarasi [orn. 1, 2, 3...]: " SEAT_NUM
SEAT_NUM="${SEAT_NUM:-1}"
if [ "$SEAT_NUM" -lt 10 ]; then
  PC_NAME="PC-0${SEAT_NUM}"
else
  PC_NAME="PC-${SEAT_NUM}"
fi

if [ "${TEACHER_IP,,}" = "auto" ]; then
  SERVER_URL="auto"
else
  SERVER_URL="ws://${TEACHER_IP}:8080/ws/agent"
fi

echo "[1/4] Gerekli Pardus paketleri kuruluyor (python3, tkinter, xdotool)..."
apt-get update -qq || true
apt-get install -y -qq python3 python3-venv python3-tk xdotool || true

echo "[2/4] Ajan dosyalari $INSTALL_DIR konumuna kopyalaniyor..."
mkdir -p "$INSTALL_DIR"
cp -r "$SCRIPT_DIR/shared" "$INSTALL_DIR/"
cp -r "$SCRIPT_DIR/student_agent" "$INSTALL_DIR/"

python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install -q websockets psutil mss Pillow

cat > "$INSTALL_DIR/config.json" <<EOF
{
  "server_url": "${SERVER_URL}",
  "lab_token": "${LAB_TOKEN}",
  "hostname": "${PC_NAME}",
  "seat_number": ${SEAT_NUM},
  "room_code": "${ROOM_CODE}",
  "telemetry_interval_sec": 2.0,
  "reconnect_interval_sec": 5.0
}
EOF

echo "[3/4] Otomatik baslatma (/etc/xdg/autostart/dravan-lab-agent.desktop) olusturuluyor..."
cat > /etc/xdg/autostart/dravan-lab-agent.desktop <<EOF
[Desktop Entry]
Type=Application
Name=DrAvanLabManager Ogrenci
Exec=env LAB_AGENT_CONFIG=${INSTALL_DIR}/config.json ${INSTALL_DIR}/venv/bin/python -m student_agent.agent
Path=${INSTALL_DIR}
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF

echo "[4/4] Ajan simdi baslatiliyor..."
nohup env LAB_AGENT_CONFIG="${INSTALL_DIR}/config.json" "${INSTALL_DIR}/venv/bin/python" -m student_agent.agent >/dev/null 2>&1 &

echo ""
echo "========================================================"
echo "  PARDUS KURULUMU TAMAMLANDI! [${PC_NAME} -> ${SERVER_URL}]"
echo "========================================================"
