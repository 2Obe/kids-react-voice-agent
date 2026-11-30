"""Run over SSH as the administrator; never exposed as a network service."""
import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_loader import load_config
from main import single_instance
from usage_tracker import UsageTracker, atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config.yaml"))
    parser.add_argument("action", choices=["enable", "disable", "mute", "unmute", "usage", "reconcile"])
    parser.add_argument("--additional-usd", help="Provider-verified missing cost (reconcile only)")
    parser.add_argument("--billing-verified", action="store_true")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.action in {"enable", "disable", "mute", "unmute"}:
        path = config.path(config.administration.control_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if args.action in {"enable", "disable"}:
            data["enabled"] = args.action == "enable"
        else:
            data["microphone_muted"] = args.action == "mute"
        atomic_json(path, data)
        print("Administrative control updated. Deployment gates still apply.")
        return
    # Ledger writes require the daemon to be stopped. Locking prevents concurrent
    # reconciliation with a live session and an accidentally cleared crash marker.
    with single_instance(config.path(config.administration.usage_path).with_suffix(".lock")):
        usage = UsageTracker(config)
        if args.action == "usage":
            print(json.dumps(usage.data, indent=2))
        else:
            if not args.billing_verified or args.additional_usd is None:
                parser.error("Reconcile requires --billing-verified and --additional-usd")
            try:
                additional = Decimal(args.additional_usd)
            except InvalidOperation:
                parser.error("Additional cost must be a number in USD, such as 0 or 0.12")
            if not additional.is_finite() or additional < 0:
                parser.error("Additional cost must be finite and nonnegative")
            entry = usage.entry()
            entry["usd"] = str(Decimal(entry["usd"]) + additional)
            usage.data["unknown_usage"] = False
            if not usage.save(force=True):
                parser.error("Billing adjustment could not be saved; retry after file access is restored")
            print("Billing adjustment recorded; usage estimates marked reconciled.")


if __name__ == "__main__":
    main()

