"""Dashboards as code: edit this file, run `python tools/gen_dashboards.py`, commit the JSON."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "grafana" / "dashboards"
DS = {"type": "prometheus", "uid": "prometheus"}


def stat(title, expr, unit="none", w=6, thresholds=None, decimals=None):
    steps = [{"color": "green", "value": None}] + [{"color": c, "value": v} for v, c in (thresholds or [])]
    p = {"type": "stat", "title": title, "datasource": DS, "gridPos": {"w": w, "h": 5},
         "targets": [{"expr": expr, "refId": "A", "datasource": DS}],
         "options": {"colorMode": "background", "graphMode": "area", "reduceOptions": {"calcs": ["lastNotNull"]}},
         "fieldConfig": {"defaults": {"unit": unit, "thresholds": {"mode": "absolute", "steps": steps}}, "overrides": []}}
    if decimals is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimals
    return p


def ts(title, targets, unit="none", w=12, stack=False):
    return {"type": "timeseries", "title": title, "datasource": DS, "gridPos": {"w": w, "h": 8},
            "targets": [{"expr": e, "legendFormat": l, "refId": chr(65 + i), "datasource": DS}
                        for i, (e, l) in enumerate(targets)],
            "fieldConfig": {"defaults": {"unit": unit, "custom": {
                "fillOpacity": 18, "lineWidth": 2, "showPoints": "never",
                "stacking": {"mode": "normal" if stack else "none"}}}, "overrides": []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}}


def table(title, expr, w=24):
    return {"type": "table", "title": title, "datasource": DS, "gridPos": {"w": w, "h": 8},
            "targets": [{"expr": expr, "format": "table", "instant": True, "refId": "A", "datasource": DS}],
            "fieldConfig": {"defaults": {}, "overrides": []}, "options": {"showHeader": True}}


def layout(panels):
    x = y = row_h = 0
    for i, p in enumerate(panels, 1):
        g = p["gridPos"]
        if x + g["w"] > 24:
            x, y, row_h = 0, y + row_h, 0
        g.update(x=x, y=y)
        x += g["w"]
        row_h = max(row_h, g["h"])
        p["id"] = i
    return panels


def dashboard(uid, title, panels, tags):
    return {"uid": uid, "title": title, "tags": ["monitoring-in-7-days"] + tags, "timezone": "browser",
            "schemaVersion": 39, "version": 1, "refresh": "10s", "time": {"from": "now-30m", "to": "now"},
            "panels": layout(panels), "templating": {"list": []}, "annotations": {"list": []}}


def by_image(expr):
    """Sum a container metric per short image name: docker.io/prom/prometheus:v2 -> prometheus."""
    return f'sum by (app) (label_replace({expr}, "app", "$1", "image", "(?:.*/)?([^/:@]+)(?::.*|@.*)?"))'


CPU = '100 - avg(rate(node_cpu_seconds_total{mode="idle"}[1m])) * 100'
MEM = "(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100"
DISK = '(1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"}) * 100'

DASHBOARDS = {
    "01-host": dashboard("host", "1 · Host", [
        stat("CPU busy", CPU, "percent", thresholds=[(70, "orange"), (85, "red")], decimals=1),
        stat("Memory used", MEM, "percent", thresholds=[(80, "orange"), (90, "red")], decimals=1),
        stat("Root disk used", DISK, "percent", thresholds=[(75, "orange"), (85, "red")], decimals=1),
        stat("Uptime", "time() - node_boot_time_seconds", "s"),
        ts("CPU by mode", [('sum by (mode) (rate(node_cpu_seconds_total{mode!="idle"}[1m])) * 100', "{{mode}}")], "percent", stack=True),
        ts("Memory", [("node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes", "used"),
                      ("node_memory_MemAvailable_bytes", "available")], "bytes"),
        ts("Load average", [("node_load1", "1m"), ("node_load5", "5m"), ("node_load15", "15m")]),
        ts("Network", [('sum(rate(node_network_receive_bytes_total{device!~"lo|veth.*|br-.*|docker.*"}[1m]))', "in"),
                       ('-sum(rate(node_network_transmit_bytes_total{device!~"lo|veth.*|br-.*|docker.*"}[1m]))', "out")], "Bps"),
    ], ["host"]),
    "02-containers": dashboard("containers", "2 · Containers", [
        stat("Running containers", 'count(container_last_seen{image!=""})'),
        stat("Restarts (15m)", 'sum(changes(container_start_time_seconds{image!=""}[15m])) or vector(0)', thresholds=[(1, "red")]),
        stat("Total CPU", 'sum(rate(container_cpu_usage_seconds_total{image!=""}[1m])) * 100', "percent", decimals=1),
        stat("Total memory", 'sum(container_memory_working_set_bytes{image!=""})', "bytes"),
        ts("CPU by image", [(by_image('rate(container_cpu_usage_seconds_total{image!=""}[1m])') + " * 100", "{{app}}")], "percent"),
        ts("Memory by image", [(by_image('container_memory_working_set_bytes{image!=""}'), "{{app}}")], "bytes"),
        ts("Uptime by image (drops = restarts)", [(by_image('time() - container_start_time_seconds{image!=""}').replace("sum by", "min by"), "{{app}}")], "s", w=24),
    ], ["containers"]),
    "03-http-uptime": dashboard("http-uptime", "3 · HTTP & Uptime", [
        stat("Endpoints up", "sum(probe_success)", thresholds=None, w=6),
        stat("Endpoints down", "count(probe_success == 0) or vector(0)", thresholds=[(1, "red")], w=6),
        stat("Uptime (24h)", "avg(avg_over_time(probe_success[24h])) * 100", "percent", decimals=2,
             thresholds=None, w=6),
        stat("Cert expiry (min days)", "min((probe_ssl_earliest_cert_expiry - time()) / 86400)", "d", w=6),
        ts("Probe status (1 = up)", [("probe_success", "{{instance}}")]),
        ts("Response time", [("probe_duration_seconds", "{{instance}}")], "s"),
        ts("App requests per second", [('sum by (status) (rate(http_requests_total[1m]))', "{{status}}")], "reqps", stack=True),
        ts("App latency p50 / p95 / p99", [
            ("histogram_quantile(0.50, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))", "p50"),
            ("histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))", "p95"),
            ("histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))", "p99")], "s"),
    ], ["http", "uptime"]),
    "04-database": dashboard("database", "4 · Database (PostgreSQL)", [
        stat("PostgreSQL up", "pg_up", thresholds=None),
        stat("Connections", "sum(pg_stat_activity_count)"),
        stat("Database size", 'sum(pg_database_size_bytes{datname="shop"})', "bytes"),
        stat("Cache hit ratio", 'sum(pg_stat_database_blks_hit{datname="shop"}) / (sum(pg_stat_database_blks_hit{datname="shop"}) + sum(pg_stat_database_blks_read{datname="shop"})) * 100', "percent", decimals=2),
        ts("Transactions per second", [('sum(rate(pg_stat_database_xact_commit{datname="shop"}[1m]))', "commit"),
                                       ('sum(rate(pg_stat_database_xact_rollback{datname="shop"}[1m]))', "rollback")], "ops"),
        ts("Rows written per second", [('sum(rate(pg_stat_database_tup_inserted{datname="shop"}[1m]))', "inserted"),
                                       ('sum(rate(pg_stat_database_tup_updated{datname="shop"}[1m]))', "updated")], "ops"),
        ts("Connections by state", [("sum by (state) (pg_stat_activity_count)", "{{state}}")], w=24),
    ], ["database"]),
    "05-business": dashboard("business", "5 · Business", [
        stat("Paid orders (1h)", 'sum(increase(shop_orders_total{status="paid"}[1h]))', decimals=0),
        stat("Revenue (1h)", "sum(increase(shop_revenue_total[1h]))", "currencyUSD", decimals=0),
        stat("Checkout failure rate", 'sum(rate(shop_orders_total{status="failed"}[5m])) / sum(rate(shop_orders_total[5m])) * 100', "percent", decimals=1, thresholds=[(3, "orange"), (5, "red")]),
        stat("Signups (1h)", "sum(increase(shop_signups_total[1h]))", decimals=0),
        ts("Orders per minute", [('sum by (status) (rate(shop_orders_total[1m])) * 60', "{{status}}")], stack=True),
        ts("Revenue per minute", [("sum(rate(shop_revenue_total[1m])) * 60", "USD/min")], "currencyUSD"),
        ts("Error rate (all requests)", [('sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m])) * 100', "5xx %")], "percent", w=24),
    ], ["business"]),
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, d in DASHBOARDS.items():
        (OUT / f"{name}.json").write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        print("wrote", name)
