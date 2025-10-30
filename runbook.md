# Runbook – Blue/Green Observability

## Alerts
- Failover detected
  - Meaning: Traffic switched pools (e.g., blue → green).
  - Action: Check failing pool health (`docker compose logs blue`/`green`, `/healthz`). If degraded, keep backup active and investigate app logs.
  - Suppress during planned toggles: set `MAINTENANCE_MODE=true`, restart `alert_watcher`.

- High error rate
  - Meaning: Upstream 5xx rate exceeded threshold over sliding window.
  - Action: Inspect app logs, healthchecks. Consider toggling pools if the primary is failing.

## Useful
- View Nginx access log: `docker compose exec nginx tail -n 20 /var/log/nginx/access.log`
- Regenerate config after changing `ACTIVE_POOL`: `docker compose up -d --force-recreate template-setup && docker compose restart nginx`