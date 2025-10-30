# Blue/Green Observability & Alerts

This task uses the project setup in stage 2 (Blue/Green) deployment and adds observability to it using the NGINX access log

## Setup
1. Copy `.env.example` to `.env` and set `SLACK_WEBHOOK_URL`.
2. Start:
   - `docker compose up -d --build template-setup`
   - `docker compose up -d`
3. Verify logs:
   - `curl -I http://localhost/healthz`
   - `docker compose exec nginx sh -c 'tail -n 5 /var/log/nginx/access.log'`

## Generate Alerts
- Failover: `docker compose stop blue` then send traffic:
  - `for i in {1..50}; do curl -s -o /dev/null -w "%{http_code}\n" http://localhost/; done`
  - Watch Slack for “Failover detected”.
- High error rate: cause 500s on active pool (or stop routes) and generate traffic — watch Slack for “High upstream error rate”.

## Files
- `nginx.conf.template` → JSON logs with pool/release/upstream fields.
- `watcher.py` → tails logs, posts Slack alerts with cooldowns.
- `docker-compose.yml` → adds `alert_watcher` and shared log volume.
- `.env.example`, `runbook.md`.