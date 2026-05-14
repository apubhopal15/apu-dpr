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
    },
    {
      name: "apu-whatsapp",
      script: "whatsapp-bot.js",
      cwd: "/home/ubuntu/apu-dpr",
      interpreter: "node",
      env: {
        NODE_ENV: "production",
        SERVER_URL: "http://127.0.0.1:3000",
        NODE_PATH: "/home/ubuntu/node_modules"
      },
      watch: false,
      restart_delay: 5000,
      max_restarts: 20,
      autorestart: true,
    }
  ]
};
