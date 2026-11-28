import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, request, jsonify

# Single source of truth: the repo-root .env, where index.js generates and
# stores API_KEY on first run. Reading it here means the shared secret never
# has to be copied between machines or kept in sync by hand.
ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ROOT_ENV)

WHATSAPP_API_URL = os.environ.get("WHATSAPP_API_URL", "http://127.0.0.1:3000")
API_KEY = os.environ.get("API_KEY")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
LOG_BODIES = os.environ.get("LOG_MESSAGE_BODIES") == "true"

if not API_KEY:
    sys.exit(f"API_KEY missing from {ROOT_ENV}. Run `npm start` once to generate it.")
if not GROQ_API_KEY:
    sys.exit(f"GROQ_API_KEY missing from {ROOT_ENV}. Add it, then rerun.")

app = Flask(__name__)


def generate_reply(message_body: str) -> str:
    resp = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
        json={
            "model": GROQ_MODEL,
            "messages": [{"role": "user", "content": message_body}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def send_whatsapp_message(number: str, message: str):
    resp = requests.post(
        f"{WHATSAPP_API_URL}/send",
        headers={"x-api-key": API_KEY},
        json={"number": number, "message": message},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


@app.post("/webhook")
def webhook():
    data = request.get_json(force=True)
    sender = data["from"]
    body = data.get("body", "")

    if request.headers.get("x-api-key") != API_KEY:
        print("[webhook] rejected: bad or missing api key", flush=True)
        return jsonify({"error": "unauthorized"}), 401

    print(f"[webhook] from={sender} body={body!r}" if LOG_BODIES
          else f"[webhook] inbound {len(body)} chars", flush=True)

    if data.get("isGroup"):
        print("[webhook] skipped: group message", flush=True)
        return jsonify({"skipped": "group message"}), 200

    try:
        reply = generate_reply(body)
    except Exception as e:
        detail = getattr(e, "response", None)
        print(f"[groq] FAILED: {e} {detail.text if detail is not None else ''}", flush=True)
        return jsonify({"error": "groq call failed"}), 500

    # Reply to the full chat id. Senders can be @lid (WhatsApp's hidden-number
    # format) as well as @c.us, and stripping the domain off a @lid id yields
    # an identifier that is not a routable phone number.
    try:
        send_whatsapp_message(sender, reply)
    except Exception as e:
        detail = getattr(e, "response", None)
        print(f"[send] FAILED: {e} {detail.text if detail is not None else ''}", flush=True)
        return jsonify({"error": "send failed"}), 500

    print(f"[webhook] replied to {sender}" if LOG_BODIES else "[webhook] replied", flush=True)
    return jsonify({"status": "sent"}), 200


if __name__ == "__main__":
    # Loopback only: this endpoint can make the linked account send messages.
    app.run(host="127.0.0.1", port=5000)
