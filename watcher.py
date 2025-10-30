import os
import time
import json
import threading
from collections import deque
import requests

# Path to the JSON access log written by Nginx
LOG_PATH = "/var/log/nginx/access_json.log"

# Config from environment
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")
ACTIVE_POOL = os.getenv("ACTIVE_POOL", "blue")
ERROR_RATE_THRESHOLD = float(os.getenv("ERROR_RATE_THRESHOLD", "2"))  # percent
WINDOW_SIZE = int(os.getenv("WINDOW_SIZE", "200"))
ALERT_COOLDOWN_SEC = int(os.getenv("ALERT_COOLDOWN_SEC", "300"))
MAINTENANCE_MODE = os.getenv("MAINTENANCE_MODE", "false").lower() == "true"

# State trackers
recent = deque(maxlen=WINDOW_SIZE)  # 1 = 5xx, 0 = non-5xx
last_pool = ACTIVE_POOL
last_failover_alert_ts = 0.0
last_error_alert_ts = 0.0


def post_slack(message: str):
    if not SLACK_WEBHOOK_URL:
        print("[watcher] SLACK_WEBHOOK_URL not set; skipping Slack post", flush=True)
        return
    try:
        resp = requests.post(SLACK_WEBHOOK_URL, json={"text": message, "mrkdwn": True}, timeout=5)
        if resp.status_code >= 300:
            print(f"[watcher] Slack post failed: {resp.status_code} {resp.text}", flush=True)
    except Exception as e:
        print(f"[watcher] Slack exception: {e}", flush=True)


def emit_alert(msg: str):
    # Ensure alerts appear in container logs (for tests/verification) AND Slack
    print(msg, flush=True)
    post_slack(msg)


def should_cooldown(last_ts: float) -> bool:
    return (time.time() - last_ts) < ALERT_COOLDOWN_SEC


def handle_line(line: str):
    global last_pool, last_failover_alert_ts, last_error_alert_ts

    # Expect JSON line per nginx log_format
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return

    # Extract fields
    status = int(data.get("status", 0) or 0)
    upstream_status_raw = (data.get("upstream_status") or "")
    upstream_status_first = upstream_status_raw.split(",")[0].strip()
    pool = (data.get("pool") or "").lower()
    release = data.get("release") or ""
    upstream_addr = data.get("upstream_addr") or ""
    req_time = data.get("request_time") or ""

    # Maintain error window (5xx by upstream_status first, fallback to status)
    is_5xx = False
    if upstream_status_first.isdigit():
        is_5xx = 500 <= int(upstream_status_first) <= 599
    elif status:
        is_5xx = 500 <= status <= 599
    recent.append(1 if is_5xx else 0)

    # Primary failover detection: explicit pool change from app headers (preferred)
    if pool in ("blue", "green") and pool != last_pool:
        if not MAINTENANCE_MODE and not should_cooldown(last_failover_alert_ts):
            direction = f"{last_pool} → {pool}"
            msg = (
                f":rotating_light: Failover detected: *{direction}*\n"
                f"- Release: `{release}`\n"
                f"- Upstream: `{upstream_addr}`\n"
                f"- Request time: `{req_time}`\n"
                f"- Window size: `{WINDOW_SIZE}`"
            )
            emit_alert(msg)
            last_failover_alert_ts = time.time()
        last_pool = pool
        # Don't return; we still want to evaluate error-rate below

    # Fallback failover detection: upstream_status shows retries (e.g., "502, 200")
    if "," in upstream_status_raw:
        new_pool = "green" if last_pool == "blue" else "blue"
        if not MAINTENANCE_MODE and not should_cooldown(last_failover_alert_ts):
            msg = (
                f":rotating_light: Failover detected: *{last_pool} → {new_pool}*\n"
                f"- Upstream status chain: `{upstream_status_raw}`\n"
                f"- Upstream: `{upstream_addr}`\n"
                f"- Window size: `{WINDOW_SIZE}`"
            )
            emit_alert(msg)
            last_failover_alert_ts = time.time()
        last_pool = new_pool

    # Error-rate detection over sliding window
    if len(recent) >= max(10, WINDOW_SIZE // 5):  # wait for some data
        rate = (sum(recent) / len(recent)) * 100.0
        if rate >= ERROR_RATE_THRESHOLD:
            if not MAINTENANCE_MODE and not should_cooldown(last_error_alert_ts):
                msg = (
                    f":warning: High upstream error rate: *{rate:.2f}%* "
                    f"(threshold {ERROR_RATE_THRESHOLD:.2f}% over last {len(recent)} reqs)\n"
                    f"- Current pool: `{last_pool}`\n"
                    f"- Example upstream status: `{upstream_status_first}`"
                )
                emit_alert(msg)
                last_error_alert_ts = time.time()


def tail_file(path: str):
    # Tail that works for both regular files and pipes (no unconditional seek)
    with open(path, "r", buffering=1) as f:
        try:
            if f.seekable():
                f.seek(0, os.SEEK_END)
        except Exception:
            pass
        while True:
            line = f.readline()
            if not line:
                time.sleep(0.2)
                continue
            handle_line(line)


def wait_for_log():
    while not os.path.exists(LOG_PATH):
        print("[watcher] waiting for log file...", flush=True)
        time.sleep(1)


def main():
    print(
        "[watcher] starting with config: "
        f"ACTIVE_POOL={ACTIVE_POOL}, THRESH={ERROR_RATE_THRESHOLD}%, "
        f"WINDOW={WINDOW_SIZE}, COOLDOWN={ALERT_COOLDOWN_SEC}s, MAINT={MAINTENANCE_MODE}",
        flush=True,
    )
    wait_for_log()
    tail_thread = threading.Thread(target=tail_file, args=(LOG_PATH,), daemon=True)
    tail_thread.start()
    # Keep container alive
    while True:
        time.sleep(5)


if __name__ == "__main__":
    main()