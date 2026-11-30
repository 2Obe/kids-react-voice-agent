import unittest
from types import SimpleNamespace as NS

from audio_manager import AudioManager
from config_loader import load_config
from tests.helpers import ROOT


class AudioTests(unittest.TestCase):
    def test_playback_clear_removes_already_buffered_audio(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        audio.enqueue(b"\x10\x00" * 100)
        out = bytearray(80)
        audio._play(out, 40, None, False)
        self.assertNotEqual(out, bytes(80))
        audio.clear()
        audio._play(out, 40, None, False)
        self.assertEqual(out, bytes(80))

    def test_capture_is_bounded_and_can_be_discarded(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        for i in range(10):
            audio._capture(bytes([i]), 1, None, False)
        self.assertEqual(len(audio.capture), 5)
        self.assertEqual(audio.capture[0], b"\x05")
        audio.discard_input()
        self.assertFalse(audio.capture)

    def test_backpressure_and_device_errors_fail_closed(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        with self.assertRaises(RuntimeError):
            audio.enqueue(bytes(24000 * 2 * 11))
        audio._capture(b"", 0, None, True)
        self.assertTrue(audio.error)
