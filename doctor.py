"""Diagnose the WhatsApp -> Flask agent -> Groq -> reply pipeline.

Run from the repo root:  python doctor.py
Prints a PASS/FAIL for every link in the chain.
"""
import os
import sys

try:
    import requests
    from dotenv import dotenv_values
except ImportError:
    sys.exit("Missing deps. Run: pip install -r flask-agent/requirements.txt")

ROOT = os.path.dirname(os.path.abspath(__file__))
root_env = dotenv_values(os.path.join(ROOT, ".env"))
flask_env = dotenv_values(os.path.join(ROOT, "flask-agent", ".env"))

ok = True


def check(label, passed, detail=""):
    global ok
    print(f"{'PASS' if passed else 'FAIL'}  {label}" + (f"  -> {detail}" if detail else ""))
    if not passed:
        ok = False
    return passed


print("\n--- config files ---")
check("root .env exists", bool(root_env), f"{len(root_env)} keys")
check("flask-agent/.env exists", bool(flask_env), f"{len(flask_env)} keys")

api_key = root_env.get("API_KEY")
webhook = root_env.get("AGENT_WEBHOOK_URL")
wa_key = flask_env.get("WHATSAPP_API_KEY")
groq_key = flask_env.get("GROQ_API_KEY")
groq_model = flask_env.get("GROQ_MODEL", "openai/gpt-oss-120b")

check("root .env has API_KEY", bool(api_key))
check("root .env has AGENT_WEBHOOK_URL", bool(webhook), webhook or "missing -> Node will never forward")
check("flask .env has WHATSAPP_API_KEY", bool(wa_key))
check("flask .env has GROQ_API_KEY", bool(groq_key))
check("API keys match between the two .env files", bool(api_key) and api_key == wa_key,
      "" if api_key == wa_key else "mismatch -> /send will return 401")

print("\n--- node server (port 3000) ---")
node_url = flask_env.get("WHATSAPP_API_URL", "http://localhost:3000")
try:
    r = requests.get(f"{node_url}/status", timeout=5)
    check("node reachable", True, r.text.strip())
    check("whatsapp client linked (ready=true)", r.json().get("ready") is True,
          "" if r.json().get("ready") else "not linked -> scan the QR from npm start")
except Exception as e:
    check("node reachable", False, f"{e}  -> is `npm start` running?")

if api_key:
    try:
        r = requests.post(f"{node_url}/send", headers={"x-api-key": api_key},
                          json={}, timeout=5)
        check("api key accepted by /send", r.status_code != 401,
              f"HTTP {r.status_code}" + (" -> wrong key" if r.status_code == 401 else ""))
    except Exception as e:
        check("api key accepted by /send", False, str(e))

print("\n--- node internal state (/debug) ---")
try:
    d = requests.get(f"{node_url}/debug", headers={"x-api-key": api_key or ""}, timeout=5).json()
    for k in ("pid", "startedAt", "me", "webhookConfigured", "webhookUrl",
              "anyEventSeen", "messagesReceived", "forwardsAttempted",
              "forwardsOk", "lastMessageFrom", "lastMessageAt",
              "lastForwardStatus", "lastError"):
        print(f"      {k} = {d.get(k)}")
    check("node has AGENT_WEBHOOK_URL loaded", d.get("webhookConfigured") is True,
          "" if d.get("webhookConfigured") else "RESTART node after editing root .env")
    if d.get("anyEventSeen", 0) == 0:
        print("      NOTE: zero whatsapp events seen -> no message has reached this process at all")
    elif d.get("messagesReceived", 0) == 0:
        print("      NOTE: events seen but 0 inbound -> you are testing from the LINKED phone; use another phone")
except Exception as e:
    print(f"      /debug unavailable ({e}) -> old node build, restart after `git pull`")

print("\n--- flask agent (port 5000) ---")
if webhook:
    try:
        r = requests.post(webhook, headers={"x-api-key": api_key or ""},
                          json={"from": "0000@c.us", "body": "doctor test",
                                "id": "x", "timestamp": 0, "isGroup": False}, timeout=90)
        # "send failed" is expected: 0000@c.us is a dummy number. Reaching that
        # point means the webhook received the payload and Groq replied, which
        # is everything this check can verify without a real conversation.
        reached_send = r.status_code == 200 or "send failed" in r.text
        check("flask webhook + groq reply path", reached_send,
              f"HTTP {r.status_code} {r.text.strip()[:120]}"
              + ("  (dummy number, send step not testable here)" if "send failed" in r.text else ""))
    except Exception as e:
        check("flask webhook responds", False, f"{e}  -> is `python app.py` running?")

print("\n--- groq api ---")
if groq_key:
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                          headers={"Authorization": f"Bearer {groq_key}"},
                          json={"model": groq_model,
                                "messages": [{"role": "user", "content": "hi"}]}, timeout=60)
        check(f"groq model '{groq_model}' usable", r.status_code == 200,
              f"HTTP {r.status_code} {r.text.strip()[:160]}")
        if r.status_code != 200:
            m = requests.get("https://api.groq.com/openai/v1/models",
                             headers={"Authorization": f"Bearer {groq_key}"}, timeout=30)
            if m.status_code == 200:
                print("      available models: " + ", ".join(x["id"] for x in m.json().get("data", [])))
    except Exception as e:
        check("groq reachable", False, str(e))

print("\n" + ("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED - see FAIL lines above") + "\n")
