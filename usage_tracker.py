"""Atomic local aggregate ledger; unknown charges block further live sessions."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from config_loader import load_pricing
from safety_manager import GateClosed

LOG = logging.getLogger("voice_agent")


class UsageReportError(ValueError):
    """Fixed diagnostic codes only; never includes server payloads."""


def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    original = path.stat() if path.exists() else None
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        if os.name == "posix":
            import stat
            os.fchmod(handle.fileno(), stat.S_IMODE(original.st_mode) if original else 0o600)
            if original and os.geteuid() == 0:
                os.fchown(handle.fileno(), original.st_uid, original.st_gid)
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    if os.name == "posix":
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def count(value) -> int:
    if type(value) is not int or value < 0:
        raise UsageReportError("invalid_token_count")
    return value


def usage_counts(metadata) -> dict[str, int]:
    """Accept sparse SDK reports; price unclassified tokens at the highest rate.

    Protobuf zero-valued counters can be absent, and SDK fields default to None.
    A partial modality breakdown must never cause those tokens to disappear.
    """
    result = {}
    direction_totals = {}
    for direction, field, total_field in (
        ("input", "prompt_tokens_details", "prompt_token_count"),
        ("output", "response_tokens_details", "response_token_count"),
    ):
        totals = {"TEXT": 0, "AUDIO": 0}
        for detail in getattr(metadata, field, None) or []:
            tokens = count(detail.token_count)
            modality = str(getattr(detail.modality, "value", detail.modality))
            if modality not in totals:
                raise UsageReportError("unsupported_modality")
            totals[modality] += tokens
        detailed = sum(totals.values())
        reported = getattr(metadata, total_field, None)
        total = detailed if reported is None else count(reported)
        if detailed > total:
            raise UsageReportError("modality_count_exceeds_total")
        direction_totals[direction] = total
        result[direction + "_text"] = totals["TEXT"]
        result[direction + "_audio"] = totals["AUDIO"]
        result[direction + "_unclassified"] = total - detailed
    for key, field in (("cached", "cached_content_token_count"),
                       ("thoughts", "thoughts_token_count"),
                       ("tool_prompt", "tool_use_prompt_token_count")):
        value = getattr(metadata, field, None)
        result[key] = 0 if value is None else count(value)
    if result["cached"] > direction_totals["input"]:
        raise UsageReportError("invalid_cached_subset")
    minimum = direction_totals["input"] + direction_totals["output"]
    known = minimum + result["thoughts"] + result["tool_prompt"]
    reported_total = getattr(metadata, "total_token_count", None)
    total = known if reported_total is None else count(reported_total)
    # Some releases include thoughts in response_token_count; retain a conservative
    # separate thought charge. Extra tokens with no direction are priced at the
    # highest input/output rate, rather than discarded or attributed to cheap text.
    if total < minimum:
        raise UsageReportError("total_below_direction_counts")
    result["unclassified"] = max(0, total - known)
    return result


class UsageTracker:
    def __init__(self, config, now=None):
        self.config = config
        self.pricing = load_pricing(config)
        self.path = config.path(config.administration.usage_path)
        self.zone = ZoneInfo(config.budget.timezone)
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.active = False
        self.reported = False
        self.last_tick = None
        self.session_cost = Decimal(0)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            self._validate()
            if self.data["in_flight"]:
                self.data["unknown_usage"] = True
                self.data["in_flight"] = False
                self.save()
        else:
            self.data = {"version": 1, "days": {}, "in_flight": False, "unknown_usage": False}
            self.save()

    def _validate(self):
        if self.data.get("version") != 1 or not isinstance(self.data.get("days"), dict):
            raise ValueError("Invalid usage ledger")
        for flag in ("in_flight", "unknown_usage"):
            if type(self.data.get(flag)) is not bool:
                raise ValueError("Invalid usage flag")
        for day, entry in self.data["days"].items():
            datetime.strptime(day, "%Y-%m-%d")
            cost, seconds = Decimal(entry["usd"]), entry["seconds"]
            if not cost.is_finite() or cost < 0 or type(seconds) not in (int, float) or not 0 <= seconds < float("inf"):
                raise ValueError("Invalid usage aggregate")
            for value in entry["tokens"].values():
                count(value)

    def save(self):
        atomic_json(self.path, self.data)

    def entry(self, when=None):
        key = (when or self.now()).astimezone(self.zone).date().isoformat()
        return self.data["days"].setdefault(key, {"usd": "0", "seconds": 0, "tokens": {}})

    def totals(self):
        key = self.now().astimezone(self.zone).date().isoformat()
        daily = self.data["days"].get(key, {"usd": "0", "seconds": 0})
        monthly = sum((Decimal(v["usd"]) for k, v in self.data["days"].items() if k[:7] == key[:7]), Decimal(0))
        return Decimal(daily["usd"]), monthly, daily["seconds"]

    def check(self):
        if self.data["unknown_usage"]:
            raise GateClosed("unknown_usage_requires_reconciliation")
        daily, monthly, seconds = self.totals()
        c, b = self.config.conversation, self.config.budget
        if b.enforce_usage_limits and seconds >= c.max_daily_minutes * 60:
            raise GateClosed("daily_duration_limit")
        reserve = Decimal(str(b.reporting_reserve_usd))
        if b.enabled and (daily + reserve >= Decimal(str(b.daily_limit)) or monthly + reserve >= Decimal(str(b.monthly_limit))):
            raise GateClosed("budget_limit")

    def begin(self):
        self.check()
        self.active = True
        self.reported = False
        reserve = Decimal(str(self.config.budget.reporting_reserve_usd))
        self.session_cost = reserve
        entry = self.entry()
        entry["usd"] = str(Decimal(entry["usd"]) + reserve)
        entry["reserved_usd"] = str(Decimal(entry.get("reserved_usd", "0")) + reserve)
        self.last_tick = self.now()
        self.data["in_flight"] = True
        self.save()  # A crash at any subsequent point cannot silently erase usage.

    def tick(self):
        if not self.active:
            return
        end = self.now()
        cursor = self.last_tick
        while cursor < end:
            local = cursor.astimezone(self.zone)
            midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), self.zone).astimezone(timezone.utc)
            boundary = min(end, midnight)
            self.entry(cursor)["seconds"] += (boundary - cursor).total_seconds()
            cursor = boundary
        self.last_tick = end
        self.save()

    def record(self, metadata):
        try:
            tokens = usage_counts(metadata)
        except (ValueError, TypeError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, UsageReportError) else "invalid_usage_structure"
            LOG.warning("usage_report_rejected reason=%s", reason)
            self.mark_unknown()
            raise GateClosed("unpriced_usage") from None
        # Every report is accounted as a request. If a provider release repeats or
        # accumulates reports, this overcounts rather than understating spend.
        cost = sum((tokens[key] * self.pricing.rate(key) for key in (
            "input_text", "input_audio", "output_text", "output_audio")), Decimal(0))
        cost += tokens["thoughts"] * self.pricing.rate("output_text")
        highest_input = max(self.pricing.rate("input_text"), self.pricing.rate("input_audio"))
        highest_output = max(self.pricing.rate("output_text"), self.pricing.rate("output_audio"))
        cost += (tokens["tool_prompt"] + tokens["input_unclassified"]) * highest_input
        cost += tokens["output_unclassified"] * highest_output
        cost += tokens["unclassified"] * max(highest_input, highest_output)
        if not any(value for key, value in tokens.items() if key != "cached"):
            return False  # Empty reports must not reset the missing-usage watchdog.
        entry = self.entry()
        entry["usd"] = str(Decimal(entry["usd"]) + cost)
        for key, value in tokens.items():
            entry["tokens"][key] = entry["tokens"].get(key, 0) + value
        self.session_cost += cost
        self.reported = True
        self.save()
        return True

    def mark_unknown(self):
        self.data["unknown_usage"] = True
        self.save()

    def finish(self, *, uncertain=False):
        if not self.active:
            return
        self.tick()
        if uncertain or not self.reported:
            self.data["unknown_usage"] = True
        self.active = False
        self.data["in_flight"] = False
        self.save()
