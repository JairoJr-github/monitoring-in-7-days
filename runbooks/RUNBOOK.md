# Incident runbook

Every alert links to a section below. Each section has the same four steps: **confirm, contain, fix, close**.

## How to run an incident

1. **Acknowledge** in the alert channel (Telegram/WhatsApp): reply "on it" so nobody duplicates work.
2. **Open the dashboard** named in the section. Write down the start time from the alert.
3. **Contain first, fix later.** Restore the service (restart, roll back, scale) before hunting the root cause.
4. **Communicate** every 30 minutes while customers are affected.
5. **Close** when the alert resolves and the dashboard is back to normal for 15 minutes.
6. **Post-incident note** within 48 hours using the template at the end of this file.

Severity:

| Severity | Meaning | Response |
|---|---|---|
| critical | Customers affected or data at risk | Act now, any hour |
| warning | Will become critical if ignored | Act within business hours |

Useful commands:

```bash
docker compose ps                       # what is running
docker compose logs --tail=200 <service>
docker compose restart <service>
curl -s localhost:9090/api/v1/alerts | jq '.data.alerts[] | {name: .labels.alertname, state}'
```

---

## HostHighCpu
Dashboard: **1 · Host**
- **Confirm:** CPU busy above 85% for 10 min. Check *CPU by mode*: high `iowait` means disk, high `user` means an application.
- **Contain:** find the process: `top -o %CPU` or **2 · Containers → CPU by container**. Restart the offender if it is runaway.
- **Fix:** add capacity, fix the hot code path, or move batch jobs off peak hours.
- **Close:** CPU below 70% for 15 min.

## HostHighMemory
Dashboard: **1 · Host**
- **Confirm:** memory above 90% for 10 min. Check **2 · Containers → Memory by container** for a container that only grows (leak).
- **Contain:** restart the leaking container; set a memory limit in `docker-compose.yml` so it cannot take the host down.
- **Fix:** profile the leak or add RAM.
- **Close:** memory below 80% for 15 min.

## HostDiskAlmostFull
Dashboard: **1 · Host**
- **Confirm:** `df -h` on the host.
- **Contain:** free space fast and safely: `docker system prune -f` (removes stopped containers and dangling images), rotate logs (`journalctl --vacuum-time=7d`).
- **Fix:** set log rotation, lower Prometheus retention, or grow the volume.
- **Close:** disk below 75%.

## TargetDown
Dashboard: Prometheus → *Status → Targets* (`:9090/targets`)
- **Confirm:** the exporter or app named in the alert stopped answering `/metrics`.
- **Contain:** `docker compose ps`; restart the service; read its logs.
- **Fix:** if it keeps dying, check memory limits and the last deploy.
- **Close:** target is green in `/targets`.

## EndpointDown
Dashboard: **3 · HTTP & Uptime**
- **Confirm:** `curl -sv <url>` from outside and from the host. DNS, TLS and HTTP errors each point to a different layer.
- **Contain:** if the last deploy is recent, roll it back. Otherwise restart the app and its proxy.
- **Fix:** read application logs from the alert start time.
- **Close:** probe green for 15 min; post an update to customers if the outage was visible.

## EndpointSlow
Dashboard: **3 · HTTP & Uptime**
- **Confirm:** response time above 2 s for 5 min. Compare *App latency p95* with *Database → Transactions per second*.
- **Contain:** scale the app or shed non-critical traffic.
- **Fix:** slow queries (check `pg_stat_statements`), missing cache, or an external dependency.
- **Close:** p95 back under target for 15 min.

## CertificateExpiresSoon
Dashboard: **3 · HTTP & Uptime → Cert expiry**
- **Confirm:** `echo | openssl s_client -connect host:443 2>/dev/null | openssl x509 -noout -enddate`
- **Fix:** renew (`certbot renew`) and reload the proxy. Check why auto-renew failed.
- **Close:** expiry above 30 days.

## ContainerRestarting
Dashboard: **2 · Containers**
- **Confirm:** `docker compose ps` shows a recent start time. `docker inspect <name> --format '{{.State.OOMKilled}}'` tells you if memory killed it.
- **Contain:** if it is restart-looping, stop it and roll back to the previous image tag.
- **Fix:** read the logs right before the restart.
- **Close:** no restart for 30 min.

## PostgresDown
Dashboard: **4 · Database**
- **Confirm:** `docker compose exec postgres pg_isready`.
- **Contain:** `docker compose restart postgres`. Do **not** delete the data volume.
- **Fix:** check disk space first (most common cause), then the Postgres logs.
- **Close:** `pg_up = 1` and the app error rate is back to normal.

## PostgresTooManyConnections
Dashboard: **4 · Database → Connections by state**
- **Confirm:** many `idle` connections means a pool leak; many `active` means slow queries.
- **Contain:** terminate idle sessions older than 10 min:
  `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state='idle' AND state_change < now() - interval '10 min';`
- **Fix:** add a connection pooler (PgBouncer) or fix the app pool size.
- **Close:** connections below 60% of max.

## HighErrorRate
Dashboard: **5 · Business → Error rate**
- **Confirm:** more than 5% of requests return 5xx. Check which path in **3 · HTTP & Uptime → App requests per second**.
- **Contain:** roll back the last deploy or disable the failing feature flag.
- **Fix:** application logs around the alert start time.
- **Close:** error rate under 1% for 15 min.

## NoOrders
Dashboard: **5 · Business**
- **Confirm:** zero paid orders in 15 min during business hours is almost never "just a slow day". Try a test purchase.
- **Contain:** check the payment provider status page and the checkout endpoint in **3 · HTTP & Uptime**.
- **Fix:** depends on the layer that broke; this alert often fires before any technical one.
- **Close:** orders flowing again; report lost revenue window in the post-incident note.

---

## Post-incident note (template)

```markdown
# <date> <short title>
- Impact: who was affected, for how long, lost revenue if known
- Detection: which alert fired, at what time
- Timeline: start, acknowledged, contained, resolved (UTC)
- Root cause: one paragraph
- What worked / what did not
- Actions: owner + due date for each
```
