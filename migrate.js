const fs = require('fs');
const path = require('path');

const NEW_DIR = path.join(__dirname, 'data', 'days');
const OLD_ENTRIES = path.join(process.env.HOME, 'dpr-system', 'entries.json');
const OLD_BOQ = path.join(process.env.HOME, 'dprbot', 'boq.json');
const CRED_FILE = path.join(process.env.HOME, 'credentials.json');
const ENV_FILE = path.join(__dirname, '.env');

if (!fs.existsSync(NEW_DIR)) fs.mkdirSync(NEW_DIR, { recursive: true });

async function migrate() {
    console.log('--- Migration Started ---');

    // 1. Migrate Entries
    if (fs.existsSync(OLD_ENTRIES)) {
        console.log('Migrating entries...');
        const entries = JSON.parse(fs.readFileSync(OLD_ENTRIES, 'utf8'));
        for (const [date, content] of Object.entries(entries)) {
            const fpath = path.join(NEW_DIR, `${date}.json`);
            // Standardize content
            const daily = {
                work: content.work || [],
                planning: content.planning || [],
                matrecv: content.matrecv || [],
                matreq: content.matreq || [],
                remarks: content.remarks || [],
                manpower: content.manpower || [],
                photos: content.photos || []
            };
            fs.writeFileSync(fpath, JSON.stringify(daily, null, 2));
            console.log(`  -> Migrated: ${date}`);
        }
    }

    // 2. Migrate BOQ
    if (fs.existsSync(OLD_BOQ)) {
        console.log('Migrating BOQ Master...');
        fs.copyFileSync(OLD_BOQ, path.join(__dirname, 'data', 'boq.json'));
    }

    // 3. Create .env
    console.log('Creating .env...');
    let saJson = '';
    if (fs.existsSync(CRED_FILE)) {
        saJson = fs.readFileSync(CRED_FILE, 'utf8').replace(/\n/g, '');
    }
    
    const telegramToken = process.env.TELEGRAM_BOT_TOKEN || 'your_telegram_bot_token';
    const envContent = `TELEGRAM_BOT_TOKEN=${telegramToken}
PORT=3000
GOOGLE_SERVICE_ACCOUNT_JSON='${saJson}'`;
    
    fs.writeFileSync(ENV_FILE, envContent);
    console.log('--- Migration Complete ---');
}

migrate();
