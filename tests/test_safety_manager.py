import tempfile
import unittest
from pathlib import Path

from safety_manager import GateClosed, SafetyManager
from tests.helpers import config_at
from usage_tracker import atomic_json


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.config = config_at(self.path)

    def test_adult_testing_requires_explicit_declarations(self):
        SafetyManager(self.config).check()
        for field in ("adult_terms_verified", "adult_testing_enabled", "data_retention_verified", "paid_service_verified"):
            with self.subTest(field=field):
                setattr(self.config.privacy, field, False)
                with self.assertRaises(GateClosed):
                    SafetyManager(self.config).check()
                setattr(self.config.privacy, field, True)

    def test_parental_approval_cannot_replace_provider_authorization(self):
        p = self.config.privacy
        p.adult_testing_enabled = False
        p.child_mode_enabled = True
        p.parental_approval_verified = p.legal_review_verified = True
        with self.assertRaisesRegex(GateClosed, "child_deployment_unauthorized"):
            SafetyManager(self.config).check()
        p.provider_authorization_verified = True
        with self.assertRaises(GateClosed):
            SafetyManager(self.config).check()
        p.provider_authorization_reference = "Administrator's separately verified agreement"
        SafetyManager(self.config).check()

    def test_invalid_missing_disabled_or_muted_admin_fails_closed(self):
        for data in ({"enabled": False, "microphone_muted": False},
                     {"enabled": True, "microphone_muted": True},
                     {"enabled": "true", "microphone_muted": False}, {"enabled": True}):
            atomic_json(self.path / "control.json", data)
            with self.assertRaises(GateClosed):
                SafetyManager(self.config).check()
        (self.path / "control.json").unlink()
        with self.assertRaises(GateClosed):
            SafetyManager(self.config).check()

    def test_unverified_full_duplex_blocked(self):
        self.config.audio.hardware_aec_verified = False
        with self.assertRaises(GateClosed):
            SafetyManager(self.config).check()
        self.config.conversation.allow_interruptions = False
        SafetyManager(self.config).check()
