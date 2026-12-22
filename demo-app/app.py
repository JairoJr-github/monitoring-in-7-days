"""Tiny sample shop: real HTTP traffic, real Postgres writes, business metrics.

It exists so the five dashboards show live data the minute the stack is up.
GET /chaos/on raises the error rate to 40% to rehearse an incident; /chaos/off stops it.
"""
import os
import random
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests", ["path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["path"],
                    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5))
ORDERS = Counter("shop_orders_total", "Orders by status", ["status"])
REVENUE = Counter("shop_revenue_total", "Paid revenue in USD")
SIGNUPS = Counter("shop_signups_total", "New customer signups")

DB = os.environ["DATABASE_URL"]
state = {"chaos": False}


def db():
    return psycopg.connect(DB, autocommit=True)


def init_db():
    for _ in range(30):
        try:
            with db() as c:
                c.execute("CREATE TABLE IF NOT EXISTS orders (id serial PRIMARY KEY, amount numeric, status text, created_at timestamptz DEFAULT now())")
            return
        except psycopg.OperationalError:
            time.sleep(2)
    raise SystemExit("database not reachable")


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b"ok", ctype="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/metrics":
            return self.reply(200, generate_latest(), CONTENT_TYPE_LATEST)
        if path in ("/chaos/on", "/chaos/off"):
            state["chaos"] = path.endswith("on")
            return self.reply(200, f"chaos={state['chaos']}".encode())
        start = time.perf_counter()
        status = self.route(path)
        LATENCY.labels(path).observe(time.perf_counter() - start)
        REQUESTS.labels(path, str(status)).inc()
        self.reply(status, b"ok" if status < 400 else b"error")

    def route(self, path):
        if path == "/health":
            return 200
        fail = random.random() < (0.4 if state["chaos"] else 0.02)
        if path == "/products":
            time.sleep(random.uniform(0.01, 0.12))
            return 500 if fail else 200
        if path == "/signup":
            SIGNUPS.inc()
            return 200
        if path == "/checkout":
            time.sleep(random.uniform(0.05, 0.4))
            amount = round(random.uniform(15, 220), 2)
            status = "failed" if fail else "paid"
            with db() as c:
                c.execute("INSERT INTO orders (amount, status) VALUES (%s, %s)", (amount, status))
            ORDERS.labels(status).inc()
            if status == "paid":
                REVENUE.inc(amount)
            return 500 if fail else 200
        return 404

    def log_message(self, *args):
        pass


def traffic():
    paths = ["/products"] * 6 + ["/checkout"] * 2 + ["/signup", "/health"]
    while True:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:8000{random.choice(paths)}", timeout=5).read()
        except Exception:
            pass
        time.sleep(random.uniform(0.2, 0.8))


if __name__ == "__main__":
    init_db()
    threading.Thread(target=traffic, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
