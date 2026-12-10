#!/usr/bin/env python3
"""Post one routine run to the private Brent HQ Alerts Discord server.

Same file in every project repo, so every message looks the same (each site posts under its own name and icon):
  #run-logs  one card per run (green ok, yellow partial, red failed)
  #alerts    a second card only when the run failed or needs Brent

Webhook URLs come from the GitHub Actions secrets DISCORD_RUNLOGS_WEBHOOK and
DISCORD_ALERTS_WEBHOOK. A missing secret means that channel is skipped. This script
never prints a webhook URL and always exits 0, so it can never break a workflow.

Example:
  python3 .github/scripts/discord_notify.py --site "Clubhouse Tonight" --job "Daily refresh" \
    --status ok --from-csv logs/ops-log.csv --summary "{notes}" \
    --field "Minutes={minutes}" --attention-if manual_help_needed
Text in {braces} is filled from the newest row of the log (--from-csv or --from-jsonl).
Nested JSON works too: {outlets[confirmed]}. A missing value shows as a dash.
"""
import argparse, csv, datetime, json, os, string, sys, urllib.request

SITE_EMOJI = {"Clubhouse Tonight": "🍸", "Iowa Game Today": "🏈", "North Pole Picks": "🎄"}
# Each site posts as its own "bot": its name and its own app icon (Brent, Dec 10, 2026). Discord webhooks accept a
# username and avatar_url on every message, so one webhook per channel is still enough. Unknown site = the webhook's default.
SITE_PROFILE = {
    "Clubhouse Tonight": ("Clubhouse Tonight", "https://clubhousetonight.com/icon-512.png"),
    "Iowa Game Today": ("Iowa Game Today", "https://iowagametoday.com/icon-512.png"),
    "North Pole Picks": ("North Pole Picks", "https://northpolepicks.com/icon-512.png"),
}
STATUS = {  # label, emoji, card colour
    "ok": ("ok", "✅", 0x2ECC71),
    "partial": ("partial", "🟡", 0xF1C40F),
    "failed": ("failed", "❌", 0xE74C3C),
}
ALIASES = {"success": "ok", "okay": "ok", "warn": "partial", "warning": "partial"}
FALSY = {"", "no", "0", "false", "none", "null", "[]", "{}", "-", "—"}


class Row(string.Formatter):
    """str.format that shows a dash for anything missing instead of raising."""

    def get_field(self, name, args, kwargs):
        try:
            return super().get_field(name, args, kwargs)
        except Exception:
            return "—", name

    def format_field(self, value, spec):
        if isinstance(value, (list, tuple)):
            value = ", ".join(str(v) for v in value) or "—"
        elif isinstance(value, dict):
            value = json.dumps(value)
        try:
            return super().format_field(value, spec)
        except Exception:
            return str(value)


def newest_row(csv_path, jsonl_path):
    try:
        if csv_path:
            with open(csv_path, newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            return rows[-1] if rows else {}
        if jsonl_path:
            with open(jsonl_path, encoding="utf-8") as f:
                lines = [ln for ln in f if ln.strip()]
            return json.loads(lines[-1]) if lines else {}
    except Exception as err:
        print(f"discord_notify: could not read the log ({err})")
    return {}


def truthy(value):
    if isinstance(value, (list, dict, tuple)):
        return bool(value)
    return str(value if value is not None else "").strip().lower() not in FALSY


def clip(text, limit):
    text = str(text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def post(hook, payload, label):
    if not hook:
        print(f"discord_notify: {label} skipped (secret not set)")
        return
    try:
        req = urllib.request.Request(
            hook,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "brent-hq-alerts/1.0 (github-actions)"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            print(f"discord_notify: {label} -> HTTP {r.status}")
    except Exception as err:  # never leak the URL, never fail the job
        print(f"discord_notify: {label} failed ({type(err).__name__}: {getattr(err, 'code', '')})")


def build(args, row):
    fmt = Row().format
    key = ALIASES.get(args.status.strip().lower(), args.status.strip().lower())
    label, mark, colour = STATUS.get(key, STATUS["failed"])
    site = f"{SITE_EMOJI.get(args.site, '🌐')} {args.site}"
    fields = []
    for spec in args.field or []:
        name, _, template = spec.partition("=")
        value = clip(fmt(template, **row) if row else template, 1000) or "—"
        fields.append({"name": clip(name, 256), "value": value, "inline": True})
    summary = clip(fmt(args.summary, **row) if (args.summary and row) else (args.summary or ""), 400)
    if not summary.strip("—-·/, "):  # nothing but dashes = nothing to say
        summary = ""
    run_url = None
    if os.environ.get("GITHUB_RUN_ID") and os.environ.get("GITHUB_REPOSITORY"):
        run_url = "{}/{}/actions/runs/{}".format(
            os.environ.get("GITHUB_SERVER_URL", "https://github.com"),
            os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"])
    job = clip(fmt(args.job, **row) if row else args.job, 80)
    needs_brent = any(truthy(row.get(k)) for k in (args.attention_if or []))
    base = {
        "fields": fields[:25],
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "footer": {"text": os.environ.get("GITHUB_REPOSITORY", "run log")},
    }
    if run_url:
        base["url"] = run_url
    log_card = dict(base, title=clip(f"{site} · {job}", 256), color=colour,
                    description=clip(f"{mark} **{label}**" + (f" · {summary}" if summary else ""), 2000))
    alert_card = None
    if label == "failed" or needs_brent:
        why = "failed" if label == "failed" else "needs Brent"
        alert_card = dict(base, title=clip(f"🚨 {site} · {job} {why}", 256),
                          color=STATUS["failed"][2] if label == "failed" else STATUS["partial"][2],
                          description=clip(summary or "Open the run for details.", 2000))
    return log_card, alert_card


def message(site, card):
    """One Discord message: the card, sent as the site's own name and icon."""
    payload = {"embeds": [card]}
    profile = SITE_PROFILE.get(site)
    if profile:
        payload["username"], payload["avatar_url"] = profile
    return payload


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", required=True)
    ap.add_argument("--job", required=True)
    ap.add_argument("--status", required=True, help="ok, partial or failed (anything else counts as failed)")
    ap.add_argument("--summary", default="")
    ap.add_argument("--field", action="append", help='"Label=text or {column}", repeatable')
    ap.add_argument("--from-csv")
    ap.add_argument("--from-jsonl")
    ap.add_argument("--attention-if", action="append", help="log column that, when set, also posts to #alerts")
    ap.add_argument("--dry-run", action="store_true", help="print the cards instead of posting")
    args = ap.parse_args()
    row = newest_row(args.from_csv, args.from_jsonl)
    log_card, alert_card = build(args, row)
    if args.dry_run:
        print(json.dumps({"run_logs": message(args.site, log_card),
                          "alerts": message(args.site, alert_card) if alert_card else None}, indent=2, ensure_ascii=False))
        return
    post(os.environ.get("DISCORD_RUNLOGS_WEBHOOK"), message(args.site, log_card), "#run-logs")
    if alert_card:
        post(os.environ.get("DISCORD_ALERTS_WEBHOOK"), message(args.site, alert_card), "#alerts")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as err:
        print(f"discord_notify: skipped ({type(err).__name__})")
    sys.exit(0)
