import tempfile
import unittest
from pathlib import Path

import yaml
from pydantic import ValidationError

from config_loader import Config, load_config
from tests.helpers import ROOT, config_at


class ConfigTests(unittest.TestCase):
    def test_default_is_offline_and_uses_google_audio_formats(self):
        c = load_config(ROOT / "config.yaml")
        self.assertFalse(c.privacy.child_mode_enabled)
        self.assertFalse(c.privacy.adult_testing_enabled)
        self.assertEqual((c.audio.input_sample_rate, c.audio.output_sample_rate), (16000, 24000))

    def test_invalid_and_obsolete_options_rejected(self):
        baseline = yaml.safe_load((ROOT / "config.yaml").read_text())
        for section, key, value in [("google", "model", "invented-model"),
                                    ("google", "voice", "invented-voice"),
                                    ("audio", "channels", 2),
                                    ("audio", "input_sample_rate", 24000),
                                    ("activation", "wake_word_engine", "unconfigured-engine"),
                                    ("activation", "wake_word", "hallo"),
                                    ("budget", "daily_limit", -1),
                                    ("budget", "daily_limit", float("nan")),
                                    ("privacy", "save_audio", True),
                                    ("safety", "web_access_enabled", True),
                                    ("activation", "mode", "unknown")]:
            with self.subTest(section=section, key=key, value=value):
                import copy
                data = copy.deepcopy(baseline)
                data[section][key] = value
                with self.assertRaises((ValueError, ValidationError)):
                    Config.model_validate(data)

    def test_paths_resolve_from_config_not_working_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            c = config_at(Path(directory))
            self.assertEqual(c.path(c.agent.system_prompt_path), (Path(directory) / "system_prompt.md").resolve())
            (Path(directory) / "system_prompt.md").write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(Path(directory) / "config.yaml")

    def test_unknown_keys_rejected(self):
        data = yaml.safe_load((ROOT / "config.yaml").read_text())
        data["legacy"] = {}
        with self.assertRaises(ValidationError):
            Config.model_validate(data)
