import os
import requests
from dotenv import load_dotenv
from flask import Flask, request, jsonify

load_dotenv()

WHATSAPP_API_URL = os.environ.get("WHATSAPP_API_URL", "http://localhost:3000")
WHATSAPP_API_KEY = os.environ["WHATSAPP_API_KEY"]
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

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
        headers={"x-api-key": WHATSAPP_API_KEY},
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

    if data.get("isGroup"):
        return jsonify({"skipped": "group message"}), 200

    reply = generate_reply(body)
    number = sender.split("@")[0]
    send_whatsapp_message(number, reply)

    return jsonify({"status": "sent"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
