import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from scripts.admin import main
from tests.helpers import config_at
from usage_tracker import UsageTracker


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = config_at(Path(self.temp.name))
        self.usage = UsageTracker(self.config)
        self.usage.entry()["usd"] = "0.25"
        self.usage.mark_unknown()

    def test_invalid_adjustment_has_clear_error_without_modifying_totals(self):
        for value in ("VERIFIED_AMOUNT", "-1", "NaN", "Infinity"):
            with self.subTest(value=value):
                error = io.StringIO()
                argv = ["admin.py", "reconcile", "--additional-usd", value, "--billing-verified"]
                with patch("sys.argv", argv), patch("scripts.admin.load_config", return_value=self.config):
                    with redirect_stderr(error), self.assertRaises(SystemExit) as exited:
                        main()
                self.assertEqual(exited.exception.code, 2)
                self.assertNotIn("Traceback", error.getvalue())
                restored = UsageTracker(self.config)
                self.assertEqual(restored.totals()[0], Decimal("0.25"))
                self.assertTrue(restored.data["unknown_usage"])

    def test_optional_adjustment_preserves_totals_and_has_no_lockout_message(self):
        output = io.StringIO()
        argv = ["admin.py", "reconcile", "--additional-usd", "0.12", "--billing-verified"]
        with patch("sys.argv", argv), patch("scripts.admin.load_config", return_value=self.config):
            with redirect_stdout(output):
                main()
        restored = UsageTracker(self.config)
        self.assertEqual(restored.totals()[0], Decimal("0.37"))
        self.assertFalse(restored.data["unknown_usage"])
        self.assertNotIn("block", output.getvalue())

    def test_unsaved_adjustment_reports_failure_instead_of_success(self):
        output, error = io.StringIO(), io.StringIO()
        argv = ["admin.py", "reconcile", "--additional-usd", "0.12", "--billing-verified"]
        with patch("sys.argv", argv), patch("scripts.admin.load_config", return_value=self.config):
            with patch("usage_tracker.atomic_json", side_effect=PermissionError(13, "locked")):
                with redirect_stdout(output), redirect_stderr(error), self.assertRaises(SystemExit) as exited:
                    main()
        self.assertEqual(exited.exception.code, 2)
        self.assertNotIn("Billing adjustment recorded", output.getvalue())
        self.assertIn("could not be saved", error.getvalue())
        self.assertEqual(UsageTracker(self.config).totals()[0], Decimal("0.25"))
