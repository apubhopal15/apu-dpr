/**
 * APU DPR Digital MEP Team — AI Router
 * Routes technical queries to the best-suited AI "Engineers"
 */

const axios = require('axios');
require('dotenv').config();

const CONFIG = {
    hf_token: process.env.HF_TOKEN,
    groq_key: process.env.GROQ_KEY,
    gemini_key: process.env.GEMINI_KEY,
    moonshot_key: process.env.MOONSHOT_API_KEY,
    openrouter_key: process.env.OPENROUTER_API_KEY,
    openrouter_model: process.env.OPENROUTER_MODEL || 'openai/gpt-5.2',
    openrouter_site_url: process.env.OPENROUTER_SITE_URL || process.env.SERVER_URL || 'http://80.225.193.121:3000',
    openrouter_site_name: process.env.OPENROUTER_SITE_NAME || 'APU DPR'
};

const MODELS = {
    pm: 'moonshot-v1-auto',                      // Kimi (Project Manager)
    electrical: 'deepseek-ai/DeepSeek-V4-Pro:novita', // DeepSeek (Electrical via HF)
    mep_logic: 'llama-3.3-70b-versatile',         // Llama (General Technical)
    vision: 'gemini-1.5-flash'                   // Gemini (Record Keeper)
};

function isErrorReply(text) {
    return !text || String(text).startsWith('[ERROR]');
}

/**
 * Call OpenRouter Chat Completions
 */
async function callOpenRouter(prompt, role = "Senior MEP Project Engineer") {
    if (!CONFIG.openrouter_key) return "[ERROR] OPENROUTER_API_KEY missing.";
    try {
        const r = await axios.post('https://openrouter.ai/api/v1/chat/completions', {
            model: CONFIG.openrouter_model,
            messages: [
                { role: "system", content: `You are the ${role} for APU SPCL Bhopal. Give practical, professional site answers with clear action points.` },
                { role: "user", content: prompt }
            ]
        }, {
            timeout: 25000,
            headers: {
                'Authorization': `Bearer ${CONFIG.openrouter_key}`,
                'Content-Type': 'application/json',
                'HTTP-Referer': CONFIG.openrouter_site_url,
                'X-OpenRouter-Title': CONFIG.openrouter_site_name
            }
        });
        return r.data.choices[0].message.content;
    } catch(e) {
        console.error("OpenRouter Error:", e.response?.data || e.message);
        return "[ERROR] OpenRouter assistant is currently offline.";
    }
}

/**
 * Call DeepSeek via Hugging Face Router
 */
async function callDeepSeek(prompt) {
    if (!CONFIG.hf_token) return "[ERROR] HF_TOKEN missing.";
    try {
        const r = await axios.post('https://router.huggingface.co/v1/chat/completions', {
            model: MODELS.electrical,
            messages: [
                { role: "system", content: "You are the Senior Electrical Engineer for the APU SPCL Bhopal Project. Provide technical B.Tech level calculations, cable sizing, and electrical logic based on IS standards." },
                { role: "user", content: prompt }
            ]
        }, {
            headers: { 'Authorization': `Bearer ${CONFIG.hf_token}`, 'Content-Type': 'application/json' }
        });
        return r.data.choices[0].message.content;
    } catch(e) {
        console.error("DeepSeek Error:", e.response?.data || e.message);
        return "[ERROR] DeepSeek Engineer is currently offline.";
    }
}

/**
 * Call Kimi via Moonshot AI
 */
async function callKimi(prompt, role = "Project Manager") {
    if (!CONFIG.moonshot_key) return "[ERROR] MOONSHOT_API_KEY missing.";
    try {
        const r = await axios.post('https://api.moonshot.cn/v1/chat/completions', {
            model: MODELS.pm,
            messages: [
                { role: "system", content: `You are the ${role} for APU SPCL Bhopal. You handle project planning, emails, HVAC logic, and AutoCAD strategy. Ensure professional tone and zero spelling errors.` },
                { role: "user", content: prompt }
            ]
        }, {
            headers: { 'Authorization': `Bearer ${CONFIG.moonshot_key}`, 'Content-Type': 'application/json' }
        });
        return r.data.choices[0].message.content;
    } catch(e) {
        console.error("Kimi Error:", e.response?.data || e.message);
        return "[ERROR] Project Manager (Kimi) is busy right now.";
    }
}

/**
 * Call Llama via Groq
 */
async function callLlama(prompt) {
    if (!CONFIG.groq_key) return "[ERROR] GROQ_KEY missing.";
    try {
        const r = await axios.post('https://api.groq.com/openai/v1/chat/completions', {
            model: MODELS.mep_logic,
            messages: [
                { role: "system", content: "You are the MEP Technical Assistant. Provide fast answers on IS codes, Fire Fighting, and general site engineering." },
                { role: "user", content: prompt }
            ]
        }, {
            headers: { 'Authorization': `Bearer ${CONFIG.groq_key}`, 'Content-Type': 'application/json' }
        });
        return r.data.choices[0].message.content;
    } catch(e) {
        return "[ERROR] Site Assistant (Llama) is away.";
    }
}

/**
 * Smart Router: Decide which AI to ask
 */
async function teamAsk(question) {
    const q = question.toLowerCase();
    let answer;

    // 1. Electrical / DeepSeek Distillation
    if (q.includes('electrical') || q.includes('electrician') || q.includes('cable') || q.includes('mcb') || q.includes('db') || q.includes('voltage') || q.includes('calculation') || q.includes('earthing') || q.includes('panel')) {
        answer = await callDeepSeek(question);
        return isErrorReply(answer) ? await callOpenRouter(question, "Senior Electrical Engineer") : answer;
    }

    // 2. Planning / HVAC / Professional Drafts
    if (q.includes('project manager') || q.includes('coordination') || q.includes('vendor') || q.includes('delay') || q.includes('plan') || q.includes('hvac') || q.includes('email') || q.includes('schedule') || q.includes('draft') || q.includes('write')) {
        answer = await callKimi(question);
        return isErrorReply(answer) ? await callOpenRouter(question, "Project Manager") : answer;
    }

    // 3. General MEP / Fire Fighting / IS Codes
    answer = await callLlama(question);
    return isErrorReply(answer) ? await callOpenRouter(question, "MEP Technical Assistant") : answer;
}

module.exports = { teamAsk, callDeepSeek, callKimi, callLlama, callOpenRouter };
