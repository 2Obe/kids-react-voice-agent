import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS

from google.genai import types

from safety_manager import GateClosed
from tests.helpers import config_at, metadata
from usage_tracker import UsageTracker


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = config_at(Path(self.temp.name))
        self.now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        self.usage = UsageTracker(self.config, now=lambda: self.now)

    def test_google_costs_include_context_cache_subset_and_thoughts(self):
        self.usage.begin()
        self.usage.record(metadata(input_audio=1000, input_text=200, output_audio=300,
                                   output_text=50, thoughts=100, cached=100, tool=20))
        self.usage.finish()
        self.assertEqual(self.usage.session_cost, Decimal("0.10706"))
        tokens = self.usage.entry()["tokens"]
        self.assertEqual(tokens["input_text"], 200)
        self.assertEqual(tokens["cached"], 100)
        restored = UsageTracker(self.config, now=lambda: self.now)
        self.assertEqual(restored.totals()[0], Decimal("0.10706"))

    def test_each_context_report_is_billed_not_subtracted_from_previous(self):
        self.usage.begin()
        self.usage.record(metadata())
        first = self.usage.session_cost - Decimal("0.1")
        self.usage.record(metadata())
        self.assertEqual(self.usage.session_cost, Decimal("0.1") + 2 * first)

    def test_unsupported_modality_ends_current_session_without_locking_next(self):
        self.usage.begin()
        m = metadata()
        m.prompt_tokens_details = [NS(modality="VIDEO", token_count=15)]
        with self.assertRaises(GateClosed):
            self.usage.record(m)
        self.assertTrue(self.usage.data["unknown_usage"])
        self.usage.check()

    def test_crash_and_missing_metadata_do_not_lock_future_sessions(self):
        self.usage.begin()
        restored = UsageTracker(self.config, now=lambda: self.now)
        self.assertTrue(restored.data["unknown_usage"])
        restored.check()
        restored.begin()
        self.assertTrue(restored.active)
        restored.finish()
        self.assertTrue(restored.data["unknown_usage"])
        restored.check()

    def test_existing_unknown_usage_flag_preserves_records_without_blocking(self):
        self.usage.entry()["usd"] = "0.201514"
        self.usage.entry()["tokens"] = {"input_text": 100}
        self.usage.mark_unknown()
        restored = UsageTracker(self.config, now=lambda: self.now)
        restored.check()
        self.assertEqual(restored.totals()[0], Decimal("0.201514"))
        self.assertEqual(restored.entry()["tokens"], {"input_text": 100})
        self.assertTrue(restored.data["unknown_usage"])

    def test_incomplete_estimates_still_enforce_budget_and_duration(self):
        self.usage.mark_unknown()
        self.usage.entry()["usd"] = "1.95"
        with self.assertRaisesRegex(GateClosed, "budget_limit"):
            self.usage.check()
        self.usage.entry()["usd"] = "0"
        self.usage.entry()["seconds"] = 3600
        with self.assertRaisesRegex(GateClosed, "daily_duration_limit"):
            self.usage.check()

    def test_daily_duration_and_monthly_budget_enforced(self):
        self.usage.entry()["seconds"] = 3600
        with self.assertRaisesRegex(GateClosed, "daily_duration_limit"):
            self.usage.check()
        self.usage.entry()["seconds"] = 0
        self.usage.entry()["usd"] = "29.95"
        self.config.budget.daily_limit = 100
        with self.assertRaisesRegex(GateClosed, "budget_limit"):
            self.usage.check()

    def test_daily_reset_and_session_duration_split_at_local_midnight(self):
        self.now = datetime(2026, 11, 30, 22, 59, 58, tzinfo=timezone.utc)
        self.usage.begin()
        self.now += timedelta(seconds=5)
        self.usage.tick()
        self.assertEqual(self.usage.data["days"]["2026-11-30"]["seconds"], 2)
        self.assertEqual(self.usage.data["days"]["2026-12-01"]["seconds"], 3)
        self.assertEqual(self.usage.totals()[:2], (Decimal(0), Decimal(0)))

    def test_corrupt_ledger_is_not_reset(self):
        self.usage.path.write_text('{"version":1,"days":{},"in_flight":"false"}')
        with self.assertRaises(ValueError):
            UsageTracker(self.config)

    def test_daily_budget_resets_but_monthly_does_not(self):
        self.usage.entry()["usd"] = "1.95"
        with self.assertRaisesRegex(GateClosed, "budget_limit"):
            self.usage.check()
        self.now += timedelta(days=1)
        self.usage.check()
        self.assertEqual(self.usage.totals()[:2], (Decimal(0), Decimal(0)))
        self.usage.entry()["usd"] = "1.95"
        self.now += timedelta(days=1)
        self.assertEqual(self.usage.totals()[:2], (Decimal(0), Decimal("1.95")))

    def test_dst_transition_counts_real_elapsed_seconds(self):
        self.now = datetime(2026, 10, 25, 0, 59, 58, tzinfo=timezone.utc)
        self.usage.begin()
        self.now += timedelta(seconds=5)
        self.usage.tick()
        self.assertEqual(self.usage.entry()["seconds"], 5)

    def test_missing_modality_and_extra_tokens_are_conservatively_priced(self):
        self.usage.begin()
        missing = metadata()
        missing.response_tokens_details = []
        self.usage.record(missing)
        self.assertEqual(self.usage.entry()["tokens"]["output_unclassified"], 22)
        self.assertEqual(self.usage.session_cost, Decimal("0.1002965"))
        unexplained = metadata()
        unexplained.total_token_count += 100
        self.usage.record(unexplained)
        self.assertEqual(self.usage.entry()["tokens"]["unclassified"], 100)
        self.assertFalse(self.usage.data["unknown_usage"])

    def test_sdk_prompt_only_report_omits_zero_output_counters(self):
        self.usage.begin()
        report = types.UsageMetadata.model_validate({
            "promptTokenCount": 500, "totalTokenCount": 500,
            "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 500}],
        })
        self.assertIsNone(report.response_token_count)
        self.assertTrue(self.usage.record(report))
        self.assertEqual(self.usage.session_cost, Decimal("0.10025"))
        self.assertFalse(self.usage.data["unknown_usage"])

    def test_sdk_report_without_modality_details_uses_highest_direction_rates(self):
        self.usage.begin()
        report = types.UsageMetadata.model_validate({
            "promptTokenCount": 500, "responseTokenCount": 50, "totalTokenCount": 550,
        })
        self.usage.record(report)
        self.assertEqual(self.usage.session_cost, Decimal("0.1021"))
        self.assertEqual(self.usage.entry()["tokens"]["input_unclassified"], 500)
        self.assertEqual(self.usage.entry()["tokens"]["output_unclassified"], 50)

    def test_total_only_report_is_charged_at_highest_overall_rate(self):
        self.usage.begin()
        self.usage.record(types.UsageMetadata(total_token_count=100))
        self.assertEqual(self.usage.session_cost, Decimal("0.1012"))

    def test_details_without_redundant_totals_are_counted(self):
        self.usage.begin()
        report = types.UsageMetadata.model_validate({
            "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 500}],
            "responseTokensDetails": [{"modality": "AUDIO", "tokenCount": 50}],
        })
        self.usage.record(report)
        self.assertEqual(self.usage.session_cost, Decimal("0.10085"))

    def test_empty_report_does_not_count_as_reported_usage(self):
        self.usage.begin()
        self.assertFalse(self.usage.record(types.UsageMetadata()))
        self.assertFalse(self.usage.reported)
        self.usage.finish()
        self.assertTrue(self.usage.data["unknown_usage"])

    def test_contradictory_or_negative_counters_still_fail_closed(self):
        self.usage.begin()
        for field in ("prompt_token_count", "response_token_count", "total_token_count"):
            with self.subTest(field=field):
                report = metadata()
                setattr(report, field, -1)
                with self.assertRaises(GateClosed):
                    self.usage.record(report)
        report = metadata()
        report.total_token_count = 1
        with self.assertRaises(GateClosed):
            self.usage.record(report)

    def test_rejection_diagnostics_do_not_log_raw_payloads(self):
        self.usage.begin()
        report = metadata()
        report.prompt_tokens_details = [NS(modality="sensitive unexpected payload", token_count=15)]
        with self.assertLogs("voice_agent", level="WARNING") as captured:
            with self.assertRaises(GateClosed):
                self.usage.record(report)
        self.assertIn("unsupported_modality", " ".join(captured.output))
        self.assertNotIn("sensitive", " ".join(captured.output))
