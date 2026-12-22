"""Alertmanager webhook -> Telegram + WhatsApp. Standard library only.

Channels turn on when their env vars are set; with none set, messages are only logged.
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID       Telegram Bot API (free)
  WHATSAPP_CALLMEBOT_PHONE, WHATSAPP_CALLMEBOT_APIKEY   CallMeBot (free, personal number)
  WHATSAPP_WEBHOOK_URL                       any gateway that takes JSON {"phone","message"}
  WHATSAPP_WEBHOOK_PHONE, WHATSAPP_WEBHOOK_TOKEN (optional Bearer token)
"""
import json
import logging
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

log = logging.getLogger("alert-relay")
ICON = {"critical": "🔴", "warning": "🟠", "info": "🔵"}
RUNBOOK_BASE = os.getenv("RUNBOOK_BASE_URL", "")


def format_alert(alert: dict) -> str:
    labels, ann = alert.get("labels", {}), alert.get("annotations", {})
    resolved = alert.get("status") == "resolved"
    sev = labels.get("severity", "info")
    head = "✅ RESOLVED" if resolved else f"{ICON.get(sev, '⚪')} {sev.upper()}"
    lines = [f"{head}: {labels.get('alertname', 'alert')}", ann.get("summary", "")]
    if labels.get("instance"):
        lines.append(f"Instance: {labels['instance']}")
    lines.append(f"Since: {alert.get('startsAt', '')[:19].replace('T', ' ')} UTC")
    if ann.get("runbook") and not resolved:
        lines.append(f"Runbook: {RUNBOOK_BASE}{ann['runbook']}")
    return "\n".join(line for line in lines if line)


def format_payload(payload: dict) -> list[str]:
    return [format_alert(a) for a in payload.get("alerts", [])]


def _send(req: urllib.request.Request) -> None:
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()


def channels(env=os.environ) -> list:
    out = []
    if env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID"):
        def telegram(text, token=env["TELEGRAM_BOT_TOKEN"], chat=env["TELEGRAM_CHAT_ID"]):
            body = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
            _send(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body))
        out.append(("telegram", telegram))
    if env.get("WHATSAPP_CALLMEBOT_PHONE") and env.get("WHATSAPP_CALLMEBOT_APIKEY"):
        def callmebot(text, phone=env["WHATSAPP_CALLMEBOT_PHONE"], key=env["WHATSAPP_CALLMEBOT_APIKEY"]):
            q = urllib.parse.urlencode({"phone": phone, "text": text, "apikey": key})
            _send(urllib.request.Request(f"https://api.callmebot.com/whatsapp.php?{q}"))
        out.append(("whatsapp-callmebot", callmebot))
    if env.get("WHATSAPP_WEBHOOK_URL"):
        def webhook(text, url=env["WHATSAPP_WEBHOOK_URL"], phone=env.get("WHATSAPP_WEBHOOK_PHONE", ""),
                    token=env.get("WHATSAPP_WEBHOOK_TOKEN", "")):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            data = json.dumps({"phone": phone, "message": text}).encode()
            _send(urllib.request.Request(url, data=data, headers=headers))
        out.append(("whatsapp-webhook", webhook))
    return out


def dispatch(payload: dict, chans: list) -> dict:
    sent = {}
    for text in format_payload(payload):
        log.info("alert\n%s", text)
        for name, fn in chans:
            try:
                fn(text)
                sent[name] = sent.get(name, 0) + 1
            except Exception as exc:  # one broken channel must not block the others
                log.error("%s failed: %s", name, exc)
    return sent


class Handler(BaseHTTPRequestHandler):
    chans: list = []

    def do_POST(self):
        if self.path != "/alert":
            self.send_error(404)
            return
        try:
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except (ValueError, TypeError):
            self.send_error(400, "invalid JSON")
            return
        body = json.dumps({"sent": dispatch(payload, self.chans)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    Handler.chans = channels()
    log.info("channels: %s", [n for n, _ in Handler.chans] or "none (log only)")
    HTTPServer(("0.0.0.0", 9095), Handler).serve_forever()
