import json
import threading
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

from wake_word_detector import WakeWordDetector, is_stop_command, normalize


class WakeTests(unittest.TestCase):
    def test_german_termination_commands(self):
        for phrase in ("Tschüss Frieda.", "Frieda, hör bitte auf.",
                       "Ich möchte nicht mehr reden.", "Beende das Gespräch.", "Bis später.", "Stopp."):
            with self.subTest(phrase=phrase):
                self.assertTrue(is_stop_command(phrase))
        for phrase in ("Was bedeutet Stopp?", "Die Geschichte handelt von Stoppuhren", "nicht stoppen"):
            self.assertFalse(is_stop_command(phrase))

    def detector(self, text, confidence=0.9, final=True):
        detector = WakeWordDetector.__new__(WakeWordDetector)
        detector.phrase = "hey frieda"
        detector.threshold = 0.5
        detector.stop_threshold = 0.7
        detector.name = "Frieda"
        detector.lock = threading.RLock()
        detector.recognizer = Mock()
        detector.recognizer.AcceptWaveform.return_value = final
        key = "result" if final else "partial_result"
        result = json.dumps({key: [{"word": word, "conf": confidence} for word in text.split()]})
        detector.recognizer.Result.return_value = result
        detector.recognizer.PartialResult.return_value = result
        return detector

    def test_exact_phrase_confidence_and_state_coordination(self):
        self.assertEqual(self.detector("hey frieda").feed(b"pcm", active=False), "wake")
        self.assertIsNone(self.detector("hey frieda", .4).feed(b"pcm", active=False))
        self.assertIsNone(self.detector("hey fritz").feed(b"pcm", active=False))
        self.assertIsNone(self.detector("hey frieda").feed(b"pcm", active=True))
        self.assertIsNone(self.detector("hallo frieda").feed(b"pcm", active=False))
        self.assertIsNone(self.detector("stopp").feed(b"pcm", active=False))
        self.assertEqual(self.detector("stopp", final=False).feed(b"pcm", active=True), "stop")

    def test_sensitivity_and_stop_confidence_are_independent(self):
        detector = self.detector("hey frieda", .4)
        detector.threshold = .3
        self.assertEqual(detector.feed(b"pcm", active=False), "wake")
        self.assertIsNone(self.detector("stopp", .6).feed(b"pcm", active=True))
