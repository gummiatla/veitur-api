"""Command-line interface: `veitur meters | readings | export | usage | accounts | dashboard`."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import httpx
from dotenv import load_dotenv

from veitur_api.accounts import Account, load_accounts, select_accounts
from veitur_api.analysis import building_of, type_name
from veitur_api.client import VeiturAPIError, VeiturClient
from veitur_api.export import (
    METER_COLUMNS,
    READING_COLUMNS,
    meter_rows,
    reading_rows,
    strip_sensitive,
    write_csv,
    write_xlsx,
)


def _parse_date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{s}' is not a yyyy-mm-dd date")


def _add_period(p: argparse.ArgumentParser) -> None:
    today = date.today()
    p.add_argument("--from", dest="date_from", type=_parse_date,
                   default=today.replace(year=today.year - 1),
                   help="start date yyyy-mm-dd (default: one year ago)")
    p.add_argument("--to", dest="date_to", type=_parse_date, default=today,
                   help="end date yyyy-mm-dd (default: today)")


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _account_for_meter(accounts: list[Account], perm: str, args: argparse.Namespace) -> Account:
    """The account a meter belongs to: the only one, or found by looking it up in each."""
    if len(accounts) == 1:
        return accounts[0]
    for acc in accounts:
        with VeiturClient(acc.key) as c:
            if any(str(m.get("permanentNumber")) == perm for m in c.meter_info(args.date_from, args.date_to)):
                return acc
    raise ValueError(f"Meter {perm} not found in any account for this period. Try --account or another --from.")


def cmd_accounts(accounts: list[Account], args: argparse.Namespace) -> None:
    for a in accounts:
        print(f"{a.id}\t{a.name}")


def cmd_meters(accounts: list[Account], args: argparse.Namespace) -> None:
    all_rows = []
    for acc in accounts:
        with VeiturClient(acc.key) as c:
            rows = meter_rows(c.meter_info(args.date_from, args.date_to))
        for r in rows:
            r["account"] = acc.name
        all_rows.extend(rows)
        if not args.json:
            print(f"== {acc.name}: {len(rows)} meter(s)")
            for m in sorted(rows, key=lambda m: (building_of(m.get("meterPlacementRemarks")), m.get("meterType") or "")):
                ended = f" (ended {m['endOfUsage'][:10]})" if m.get("endOfUsage") else ""
                print(f"  {m.get('permanentNumber')}\t{type_name(m.get('meterType')):<12}"
                      f"{m.get('meterPlacementRemarks') or ''}{ended}")
    if args.json:
        _print_json(all_rows)


def cmd_readings(accounts: list[Account], args: argparse.Namespace) -> None:
    acc = _account_for_meter(accounts, args.meter, args)
    with VeiturClient(acc.key) as c:
        history = c.reading_history(args.meter, args.date_from, args.date_to)
    if args.json:
        _print_json(strip_sensitive(history))
        return
    rows = reading_rows(history)
    print(f"{acc.name} / meter {args.meter}: {len(rows)} readings, total usage {history.get('totalUsage')}")
    for r in rows:
        flag = "  <- new meter" if r.get("readingType") == "E" else ""
        print(f"{r.get('readingDate')}\t{r.get('readingValue')}\t"
              f"usage {r.get('usage')} over {r.get('readingDays')} d{flag}")


def cmd_export(accounts: list[Account], args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    meters: list[dict] = []
    readings: list[dict] = []
    for acc in accounts:
        with VeiturClient(acc.key) as c:
            acc_meters = meter_rows(c.meter_info(args.date_from, args.date_to))
            print(f"{acc.name}: {len(acc_meters)} meter(s)")
            seen: set[str] = set()
            for m in acc_meters:
                m["account"] = acc.name
                perm = m.get("permanentNumber")
                if perm is None or str(perm) in seen:  # /info may list a meter more than once
                    continue
                seen.add(str(perm))
                try:
                    rows = reading_rows(c.reading_history(perm, args.date_from, args.date_to))
                except VeiturAPIError as e:
                    print(f"  {perm}: failed ({e})", file=sys.stderr)
                    continue
                for r in rows:
                    r["account"] = acc.name
                print(f"  {perm}: {len(rows)} readings")
                readings.extend(rows)
            meters.extend(acc_meters)

    stem = f"veitur_{args.date_from}_{args.date_to}"
    written: list[Path] = []
    if args.format in ("csv", "both"):
        delim, dec = (",", ".") if args.standard_csv else (";", ",")
        for name, rows, cols in (("meters", meters, METER_COLUMNS),
                                 ("readings", readings, READING_COLUMNS)):
            path = out / f"{stem}_{name}.csv"
            write_csv(path, rows, cols, delimiter=delim, decimal=dec)
            written.append(path)
    if args.format in ("xlsx", "both"):
        path = out / f"{stem}.xlsx"
        write_xlsx(path, {"Meters": (meters, METER_COLUMNS),
                          "Readings": (readings, READING_COLUMNS)})
        written.append(path)

    for p in written:
        print(f"Wrote {p}")


def cmd_usage(accounts: list[Account], args: argparse.Namespace) -> None:
    acc = _account_for_meter(accounts, args.meter, args)
    print("Requesting usage series (this endpoint has been hanging ~100 s server-side)...",
          file=sys.stderr)
    with VeiturClient(acc.key) as c:
        _print_json(c.usage_series(args.meter, args.date_from, args.date_to))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="veitur", description="Veitur meter data API client")
    sub = parser.add_subparsers(dest="command", required=True)

    acct = argparse.ArgumentParser(add_help=False)
    acct.add_argument("-a", "--account", help="only this account (id or name; see `veitur accounts`)")

    p = sub.add_parser("accounts", help="list the accounts (API keys) configured in .env")
    p.set_defaults(func=cmd_accounts)

    p = sub.add_parser("meters", parents=[acct], help="list meters active in a period")
    _add_period(p)
    p.add_argument("--json", action="store_true", help="print raw JSON (without kennitala)")
    p.set_defaults(func=cmd_meters)

    p = sub.add_parser("readings", parents=[acct], help="reading history for one meter")
    p.add_argument("meter", help="permanent number of the meter")
    _add_period(p)
    p.add_argument("--json", action="store_true", help="print raw JSON (without kennitala)")
    p.set_defaults(func=cmd_readings)

    p = sub.add_parser("export", parents=[acct], help="export meters + reading history to CSV/Excel")
    _add_period(p)
    p.add_argument("--out", default="output", help="output folder (default: output)")
    p.add_argument("--format", choices=["csv", "xlsx", "both"], default="xlsx")
    p.add_argument("--standard-csv", action="store_true",
                   help="use ',' separator and '.' decimals instead of Icelandic Excel style")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("usage", parents=[acct],
                       help="usage time series for one meter (currently broken at Veitur)")
    p.add_argument("meter", help="permanent number of the meter")
    today = date.today()
    p.add_argument("--from", dest="date_from", type=_parse_date, default=today - timedelta(days=1))
    p.add_argument("--to", dest="date_to", type=_parse_date, default=today)
    p.set_defaults(func=cmd_usage)

    p = sub.add_parser("dashboard", help="open the dashboard in your browser")
    p.add_argument("--port", type=int, default=8501)

    return parser


def run_dashboard(port: int, open_browser: bool = True) -> int:
    import subprocess
    import threading
    import time
    import webbrowser

    app = Path(__file__).with_name("dashboard.py")
    url = f"http://localhost:{port}"
    # headless=true skips Streamlit's first-run email prompt (which blocks or
    # crashes without a terminal); we open the browser ourselves once it's up.
    cmd = [sys.executable, "-m", "streamlit", "run", str(app),
           "--server.port", str(port), "--server.address", "localhost",
           "--server.headless", "true", "--browser.gatherUsageStats", "false"]

    def open_when_ready() -> None:
        for _ in range(60):
            try:
                httpx.get(f"{url}/_stcore/health", timeout=1).raise_for_status()
                webbrowser.open(url)
                return
            except httpx.HTTPError:
                time.sleep(0.5)

    print(f"Starting dashboard at {url} (press Ctrl+C or close this window to stop)")
    if open_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        return subprocess.call(cmd)
    except KeyboardInterrupt:
        return 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    if args.command == "dashboard":
        return run_dashboard(args.port)
    if getattr(args, "date_from", None) and args.date_from > args.date_to:
        print("--from must be on or before --to", file=sys.stderr)
        return 2
    try:
        accounts = load_accounts()
        if not accounts:
            raise ValueError("No API key. Add VEITUR_KEY (or VEITUR_KEY_<NAME>) to the .env file.")
        accounts = select_accounts(accounts, getattr(args, "account", None))
        args.func(accounts, args)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    except VeiturAPIError as e:
        print(f"Veitur API error: {e}", file=sys.stderr)
        return 1
    except httpx.TimeoutException:
        print("Request timed out.", file=sys.stderr)
        return 1
    except httpx.HTTPError as e:
        print(f"Network error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
