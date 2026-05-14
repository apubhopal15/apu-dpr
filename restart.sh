#!/bin/bash
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"
cd ~/apu-dpr-server
unzip -o apu-dpr-update-v5.zip || echo "No update zip found, continuing..."
pm2 restart dpr-dashboard || pm2 start server.js --name dpr-dashboard
pm2 restart telegram-bot || pm2 start telegram-bot.js --name telegram-bot
pm2 restart whatsapp-bot || pm2 start whatsapp-bot.js --name whatsapp-bot
pm2 save
pm2 status
