import os
import requests
from flask import Flask, request, jsonify

WHATSAPP_API_URL = os.environ.get("WHATSAPP_API_URL", "http://localhost:3000")
WHATSAPP_API_KEY = os.environ["WHATSAPP_API_KEY"]

app = Flask(__name__)


def generate_reply(message_body: str) -> str:
    # Plug in your AI agent call here (Anthropic, OpenAI, LangChain, etc.)
    return f"Echo: {message_body}"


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
