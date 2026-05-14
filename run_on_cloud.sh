#!/bin/bash
# ═══════════════════════════════════════════════════════════════════
#  APU DPR — ORACLE CLOUD FULL DEPLOY + RUN SCRIPT
#  Run this ON the Oracle VM after uploading files
#  Usage: bash run_on_cloud.sh
# ═══════════════════════════════════════════════════════════════════
set -e
APP_DIR="/home/ubuntu/apu-dpr"
cd "$APP_DIR"

echo "═══════════════════════════════════════════"
echo "  APU DPR — Cloud Setup & Run"
echo "  $(date)"
echo "═══════════════════════════════════════════"

# 1. Install system deps if needed
echo "[1] Checking system packages..."
sudo apt-get update -y -q
sudo apt-get install -y -q python3 python3-pip python3-venv python3-dev

# 2. Install PM2 if missing
if ! command -v pm2 &> /dev/null; then
    echo "[2] Installing PM2..."
    sudo apt-get install -y -q nodejs npm
    sudo npm install -g pm2
else
    echo "[2] PM2 already installed ✓"
fi

# 3. Setup venv
echo "[3] Setting up Python virtual environment..."
python3 -m venv venv
source venv/bin/activate

# 4. Install Python packages
echo "[4] Installing Python dependencies..."
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "    Dependencies installed ✓"

# 5. Create data directories
echo "[5] Creating data directories..."
mkdir -p data/days data/photos data/documents final-dpr worktracker_templates

# 6. Open firewall port 3000 (Oracle Cloud iptables)
echo "[6] Opening firewall port 3000..."
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 3000 -j ACCEPT 2>/dev/null || true
sudo sh -c 'iptables-save > /etc/iptables/rules.v4' 2>/dev/null || true

# 7. Write PM2 ecosystem config
echo "[7] Writing PM2 config..."
cat > "$APP_DIR/ecosystem.config.js" << 'EOFPM2'
module.exports = {
  apps: [
    {
      name: "apu-server",
      script: "/home/ubuntu/apu-dpr/venv/bin/uvicorn",
      args: "main:app --host 0.0.0.0 --port 3000",
      cwd: "/home/ubuntu/apu-dpr",
      interpreter: "none",
      env: { PYTHONUNBUFFERED: "1" },
      watch: false,
      restart_delay: 3000,
      max_restarts: 20,
      autorestart: true,
    },
    {
      name: "apu-telegram",
      script: "/home/ubuntu/apu-dpr/venv/bin/python",
      args: "telegram_bot.py",
      cwd: "/home/ubuntu/apu-dpr",
      interpreter: "none",
      env: { PYTHONUNBUFFERED: "1" },
      watch: false,
      restart_delay: 5000,
      max_restarts: 20,
      autorestart: true,
    }
  ]
};
EOFPM2

# 8. Stop any existing processes
echo "[8] Stopping existing PM2 processes..."
pm2 stop all 2>/dev/null || true
pm2 delete all 2>/dev/null || true

# 9. Start all services
echo "[9] Starting all services with PM2..."
pm2 start ecosystem.config.js

# 10. Save PM2 list & enable startup
echo "[10] Enabling auto-start on VM reboot..."
pm2 save
pm2 startup systemd -u ubuntu --hp /home/ubuntu 2>/dev/null || pm2 startup 2>/dev/null || true

# 11. Wait and verify
echo "[11] Waiting for server to start..."
sleep 5
if curl -s http://localhost:3000/api/health | grep -q "healthy"; then
    echo ""
    echo "✅ ══════════════════════════════════════════════"
    echo "   SERVER IS RUNNING!"
    echo ""
    echo "   Dashboard  : http://$(curl -s ifconfig.me 2>/dev/null || echo 'YOUR_IP'):3000"
    echo "   WorkTracker: http://$(curl -s ifconfig.me 2>/dev/null || echo 'YOUR_IP'):3000/worktracker"
    echo "   API Docs   : http://$(curl -s ifconfig.me 2>/dev/null || echo 'YOUR_IP'):3000/docs"
    echo "   PM2 Status : pm2 status"
    echo "   PM2 Logs   : pm2 logs apu-server"
    echo "══════════════════════════════════════════════"
else
    echo "⚠️  Server health check failed. Check logs:"
    pm2 logs apu-server --lines 20 --nostream
fi

pm2 status
