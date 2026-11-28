const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcodeTerminal = require('qrcode-terminal');
const qrcode = require('qrcode');
const express = require('express');
require('dotenv').config();

const PORT = process.env.PORT || 3000;

const ENV_PATH = path.join(__dirname, '.env');
let API_KEY = process.env.API_KEY;
if (!API_KEY) {
  API_KEY = crypto.randomBytes(24).toString('hex');
  fs.appendFileSync(ENV_PATH, `API_KEY=${API_KEY}\n`);
  console.log(`Generated new API key and saved to .env: ${API_KEY}`);
}

function requireApiKey(req, res, next) {
  const key = req.header('x-api-key');
  if (key !== API_KEY) {
    return res.status(401).json({ error: 'Invalid or missing API key' });
  }
  next();
}

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: './session' }),
  puppeteer: {
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox'],
  },
});

let ready = false;

client.on('qr', (qr) => {
  console.log('Scan this QR code with WhatsApp (Settings > Linked Devices > Link a Device):\n');
  qrcodeTerminal.generate(qr, { small: true });
  qrcode.toFile(path.join(__dirname, 'qr.png'), qr, { width: 400 }, (err) => {
    if (err) console.error('Failed to write qr.png:', err);
    else console.log('QR code image saved to qr.png');
  });
});

client.on('authenticated', () => {
  console.log('Authenticated. Session saved to ./session');
});

client.on('ready', () => {
  ready = true;
  console.log(`Client is ready. Logged in as: ${client.info.pushname} (${client.info.wid.user})`);
});

client.on('disconnected', (reason) => {
  ready = false;
  console.log('Client disconnected:', reason);
});

const AGENT_WEBHOOK_URL = process.env.AGENT_WEBHOOK_URL || 'http://127.0.0.1:5000/webhook';
const LOG_BODIES = process.env.LOG_MESSAGE_BODIES === 'true';

// Counters surfaced on GET /debug so the pipeline can be diagnosed without
// needing to read this process's terminal output.
const stats = {
  startedAt: new Date().toISOString(),
  anyEventSeen: 0,
  messagesReceived: 0,
  forwardsAttempted: 0,
  forwardsOk: 0,
  lastMessageFrom: null,
  lastMessageAt: null,
  lastForwardStatus: null,
  lastError: null,
};

// message_create fires for every message including our own, so it tells us
// whether the WhatsApp connection is live even when 'message' stays silent.
client.on('message_create', (msg) => {
  stats.anyEventSeen += 1;
  if (!stats.lastMessageAt) stats.lastMessageAt = new Date().toISOString();
});

client.on('message', async (msg) => {
  // Message bodies stay out of the logs unless explicitly opted in, so a
  // terminal scrollback or redirected stdout never accumulates chat content.
  console.log(
    LOG_BODIES ? `[incoming] ${msg.from}: ${msg.body}` : `[incoming] ${msg.body.length} chars`
  );
  stats.messagesReceived += 1;
  stats.lastMessageFrom = msg.from;
  stats.lastMessageAt = new Date().toISOString();

  if (!AGENT_WEBHOOK_URL) {
    stats.lastError = 'AGENT_WEBHOOK_URL not set - message not forwarded';
    console.error(stats.lastError);
    return;
  }

  stats.forwardsAttempted += 1;
  try {
    const resp = await fetch(AGENT_WEBHOOK_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-api-key': API_KEY },
      body: JSON.stringify({
        from: msg.from,
        body: msg.body,
        id: msg.id._serialized,
        timestamp: msg.timestamp,
        isGroup: msg.from.endsWith('@g.us'),
      }),
    });
    stats.lastForwardStatus = resp.status;
    if (resp.ok) stats.forwardsOk += 1;
    else stats.lastError = `webhook returned HTTP ${resp.status}`;
    console.log(`[forward] ${AGENT_WEBHOOK_URL} -> HTTP ${resp.status}`);
  } catch (err) {
    stats.lastError = `forward failed: ${err.message}`;
    console.error('Failed to forward message to agent webhook:', err.message);
  }
});

client.initialize();

// --- HTTP API ---
const app = express();
app.use(express.json());

app.get('/status', (req, res) => {
  res.json({ ready });
});

app.get('/debug', requireApiKey, (req, res) => {
  res.json({
    ready,
    pid: process.pid,
    webhookConfigured: Boolean(AGENT_WEBHOOK_URL),
    webhookUrl: AGENT_WEBHOOK_URL || null,
    me: ready && client.info ? client.info.wid.user : null,
    ...stats,
  });
});

app.get('/contacts', requireApiKey, async (req, res) => {
  if (!ready) return res.status(503).json({ error: 'WhatsApp client not ready yet' });
  try {
    const contacts = await client.getContacts();
    res.json(contacts.filter((c) => c.name || c.pushname).map((c) => ({ id: c.id._serialized, name: c.name, pushname: c.pushname, isGroup: c.isGroup })));
  } catch (err) {
    console.error('getContacts failed:', err);
    res.status(500).json({ error: err.message });
  }
});

app.get('/chats', requireApiKey, async (req, res) => {
  if (!ready) return res.status(503).json({ error: 'WhatsApp client not ready yet' });
  try {
    const chats = await client.getChats();
    res.json(chats.map((c) => ({ id: c.id._serialized, name: c.name, isGroup: c.isGroup })));
  } catch (err) {
    console.error('getChats failed:', err);
    res.status(500).json({ error: err.message });
  }
});

// POST /send { "number": "919876543210", "message": "hello" }
// number is in international format without + or leading zeros
app.post('/send', requireApiKey, async (req, res) => {
  if (!ready) return res.status(503).json({ error: 'WhatsApp client not ready yet' });

  const { number, message } = req.body;
  if (!number || !message) {
    return res.status(400).json({ error: 'number and message are required' });
  }

  try {
    const chatId = number.includes('@') ? number : `${number}@c.us`;
    const sent = await client.sendMessage(chatId, message);
    res.json({ success: true, id: sent.id._serialized });
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

// Bind to loopback only. The API drives a logged-in WhatsApp account, so it
// must not be reachable from the rest of the network.
app.listen(PORT, '127.0.0.1', () => {
  console.log(`HTTP API listening on http://127.0.0.1:${PORT} (loopback only)`);
});
