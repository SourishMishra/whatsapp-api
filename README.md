# WhatsApp API

Links your personal WhatsApp account via [whatsapp-web.js](https://wwebjs.dev/) and exposes a small HTTP API for sending messages.

## Setup

```bash
npm install
cp .env.example .env     # then fill in GROQ_API_KEY
npm start
```

`API_KEY` is generated on first run and appended to `.env`. The Flask agent
reads that same file, so the shared secret never has to be copied between the
two processes — the only value you supply by hand is `GROQ_API_KEY`.

On first run a QR code prints to the terminal (and is saved to `qr.png`). On your phone open
**WhatsApp → Settings → Linked Devices → Link a Device** and scan it.

The QR refreshes every ~20 seconds, so scan it from a live terminal.

After scanning, the session is saved to `./session/` and you won't need to scan
again on subsequent runs.

## Endpoints

Server listens on `http://127.0.0.1:3000` (override with `PORT`), loopback only.
Every endpoint except `/status` requires the `x-api-key` header, set to the
`API_KEY` value in `.env`.

### `GET /status`

```json
{ "ready": true }
```

`ready` is false until the QR has been scanned and the client has finished loading.

### `POST /send`

```bash
curl -X POST http://127.0.0.1:3000/send \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $API_KEY" \
  -d '{"number": "919876543210", "message": "hello"}'
```

`number` is in international format with country code, no `+` and no leading
zeros. Response:

```json
{ "success": true, "id": "true_919876543210@c.us_3EB0..." }
```

## AI agent

Incoming messages are POSTed to `AGENT_WEBHOOK_URL` (default
`http://127.0.0.1:5000/webhook`). `flask-agent/` is a reference receiver that
answers with Groq:

```bash
cd flask-agent
pip install -r requirements.txt
python app.py
```

It replies to direct messages from anyone; group messages are skipped. Swap the
body of `generate_reply()` to change the model or provider.

## Troubleshooting

```bash
python doctor.py
```

Checks config, both servers, the WhatsApp link, forward counters and the Groq
model, printing PASS/FAIL for each.

Note that `message` does not fire for messages you send yourself
(`Client.js` returns early on `msg.id.fromMe`), so test from a second phone.

## Notes

- This uses an unofficial library that drives WhatsApp Web in a headless Chrome
  instance. It is against WhatsApp's Terms of Service and accounts can be banned
  for automated use. Fine for personal projects; use the official
  [Cloud API](https://developers.facebook.com/docs/whatsapp/cloud-api) for anything
  business-facing.
- `session/` holds your login credentials. Never commit it or share it — it grants
  full access to your WhatsApp account.
