# Runbook: live collector (`stellwerk collect`)

The collector polls gtfs.de's GTFS-RT feed every 30 s, keeps rail trips, and writes changed stop-time updates to hourly Parquet ([ADR-0010](../adr/0010-collector-design.md)). Its archive cannot be recreated later, so the goal is: **no gaps**.

> Status: run locally on 2026-12-17 for 30 minutes (numbers below). **Not yet deployed on a VPS.** The steps here are the intended procedure for a small Debian/Ubuntu VM (for example a Hetzner CX22); they have not been executed on one.

## What a healthy run looks like (measured locally, 2026-12-17)

| Measure | 30-minute run `20261217T215718Z-efc1113c` |
|---|---|
| Polls | 60 (52 new feeds, 8 HTTP 304), 0 failures |
| Feed age at poll (header timestamp to poll) | median 5.6 s, max 35.5 s |
| Rail trip updates per feed | about 5,250–5,900 of about 29,000–34,000 trip updates |
| Rail stop-time updates seen / written | 1,877,766 / 87,512 (4.7 % changed) |
| Files / bytes | 6 Parquet files, 736 KB (about 35 MB per day extrapolated) |
| Largest gap between polls with changes | 60 s (0 gaps over 300 s) |
| Rows dropped by the row contract | 111 (`delay_out_of_range`, delays more than an hour early, [FAIL-004](../failures/FAIL-004-implausible-db-times.md)) |
| Resident memory | about 46 MB |

Reproduce: `make collect DURATION=1800`, then `uv run stellwerk archive-stats --root data/live/stop_time_updates`.

## Install (intended procedure, not yet run)

```bash
# as root on the VM
adduser --system --group --home /opt/stellwerk stellwerk
mkdir -p /var/lib/stellwerk && chown stellwerk:stellwerk /var/lib/stellwerk
apt-get install -y git build-essential            # compiler for LightGBM's source build
sudo -u stellwerk bash -c '
  curl -LsSf https://astral.sh/uv/install.sh | sh
  git clone https://github.com/Vijay190899/stellwerk.git /opt/stellwerk
  cd /opt/stellwerk && ~/.local/bin/uv python install 3.12 && ~/.local/bin/uv sync --locked --no-dev
'
cp /opt/stellwerk/deploy/systemd/stellwerk-collector.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now stellwerk-collector
```

The unit runs as an unprivileged user, can write only `/var/lib/stellwerk`, restarts after 15 s on any exit, and is capped at 512 MB.

## Operate

| Task | Command |
|---|---|
| Status and recent logs | `systemctl status stellwerk-collector` · `journalctl -u stellwerk-collector -n 50 -o cat \| jq .` |
| One run's log lines | `journalctl -u stellwerk-collector -o cat \| jq 'select(.run_id=="<id>")'` |
| Metrics | `curl -s 127.0.0.1:9108/metrics \| grep ^stellwerk_` |
| Archive health (gaps, rows per category) | `uv run stellwerk archive-stats --root /var/lib/stellwerk/live/stop_time_updates` |
| Graceful restart (flushes the buffer first) | `systemctl restart stellwerk-collector` |
| Run summaries | `/var/lib/stellwerk/live/_runs/<run_id>.json` |
| Offsite copy (planned) | nightly `rclone copy /var/lib/stellwerk/live hetzner-s3:stellwerk-archive/live` |

Disk: about 35 MB per day, about 1 GB per month; check `df -h /var/lib/stellwerk` monthly.

## Alerts (Prometheus rules to add with the monitoring stack in stage 4)

```yaml
groups:
  - name: stellwerk-collector
    rules:
      - alert: CollectorNoSuccessfulPoll
        expr: time() - stellwerk_collector_last_success_timestamp_seconds > 300
        for: 2m
        annotations: {summary: "No successful poll for 5 minutes: archive gap is forming"}
      - alert: CollectorFeedStale
        expr: stellwerk_collector_feed_age_seconds > 300
        for: 10m
        annotations: {summary: "gtfs.de serves a feed older than 5 minutes"}
      - alert: CollectorFailuresRising
        expr: sum(rate(stellwerk_collector_failures_total[15m])) > 0.02
        annotations: {summary: "More than about 1 failed poll in 2 over 15 minutes"}
      - alert: CollectorRailCoverageDropped
        expr: stellwerk_collector_rail_trip_updates < 1000
        for: 30m
        annotations: {summary: "Rail trip updates collapsed: static index stale or upstream change"}
      - alert: CollectorContractDrops
        expr: rate(stellwerk_collector_invalid_rows_total[1h]) > 1
        annotations: {summary: "Row contract drops above baseline (FAIL-004 signature or schema drift)"}
```

## When something goes wrong

| Symptom | Likely cause | Action |
|---|---|---|
| `failures_total{kind="upstream_unavailable"}` rising | gtfs.de down or network | Nothing: the collector retries with backoff and keeps polling. Note the gap in [BUILD_LOG](../BUILD_LOG.md) if it lasts longer than 5 min. |
| `kind="upstream_rejected"` (4xx) | URL moved, blocked user agent | Check <https://gtfs.de/en/realtime/>; update `--url`; contact gtfs.de if blocked. |
| `kind="schema_drift"` | Feed is not GTFS-RT 2.x full dataset, or static GTFS changed columns | Save a sample (`curl -o sample.pb …`), open a FAIL record, adapt the parser with a test. |
| `kind="data_contract_violation"` | More than 5 % of rail rows invalid in one feed | Inspect the invalid reasons metric; do not loosen the contract without a FAIL record. |
| `kind="stale_feed"` | Upstream serves an old feed | Data is still archived; check again after 30 min. |
| `rail_trip_updates` near zero | Static GTFS replaced, trip IDs changed (e.g. timetable change) | Restart: the collector refreshes the static feeds (conditional GET) on start. |
| Leftover `.part-*.parquet.tmp` files | Process was killed hard (SIGKILL, power loss) | Safe to delete; completed files are never partial. |

## Licence reminder

The archive is derived from CC BY-SA 4.0 data. Do not publish it, or anything derived from it, without the same licence and attribution ([NOTICE](../../NOTICE)).
