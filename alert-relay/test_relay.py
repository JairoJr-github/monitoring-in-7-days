import relay

FIRING = {
    "alerts": [{
        "status": "firing",
        "labels": {"alertname": "EndpointDown", "severity": "critical", "instance": "http://demo-app:8000/health"},
        "annotations": {"summary": "http://demo-app:8000/health is not answering 2xx", "runbook": "runbooks/RUNBOOK.md#endpointdown"},
        "startsAt": "2026-12-22T14:00:00.000Z",
    }]
}


def test_firing_message_has_severity_summary_and_runbook():
    text = relay.format_payload(FIRING)[0]
    assert text.startswith("🔴 CRITICAL: EndpointDown")
    assert "not answering 2xx" in text
    assert "Runbook: runbooks/RUNBOOK.md#endpointdown" in text
    assert "2026-12-22 14:00:00 UTC" in text


def test_resolved_message_drops_runbook():
    alert = dict(FIRING["alerts"][0], status="resolved")
    text = relay.format_alert(alert)
    assert text.startswith("✅ RESOLVED: EndpointDown")
    assert "Runbook" not in text


def test_channels_follow_env():
    assert relay.channels({}) == []
    env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1", "WHATSAPP_WEBHOOK_URL": "http://x"}
    assert [n for n, _ in relay.channels(env)] == ["telegram", "whatsapp-webhook"]


def test_broken_channel_does_not_stop_others():
    got = []

    def broken(_):
        raise OSError("down")

    sent = relay.dispatch(FIRING, [("a", broken), ("b", got.append)])
    assert sent == {"b": 1} and len(got) == 1
