"""Offline German phrase detection. The model is loaded only from a local path."""
from __future__ import annotations

import json
import re
import threading


def normalize(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE))


def is_stop_command(text: str, name: str = "Frieda") -> bool:
    text = normalize(text)
    name = normalize(name)
    phrases = {"stopp", "stop", "tschüss", "tschüss " + name, "tschuess " + name,
               "hör bitte auf", "höre bitte auf", name + " hör bitte auf",
               "ich möchte nicht mehr reden", "beende das gespräch", "bis später"}
    return text in phrases


class WakeWordDetector:
    def __init__(self, config):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)  # Native recognizer must never print recognized content.
        model_path = config.path(config.activation.wake_word_model_path)
        if not model_path.is_dir():
            raise ValueError("Install a local German Vosk model; see README.md")
        self.model = Model(model_path=str(model_path))  # No language/name auto-download.
        self.phrase = normalize(config.activation.wake_word)
        missing = [word for word in self.phrase.split() if self.model.vosk_model_find_word(word) < 0]
        if missing:
            raise ValueError("Wake phrase contains words absent from this model's vocabulary; "
                             "adapt the German model or configure another tested phrase")
        self.recognizer = KaldiRecognizer(self.model, 16000)
        # Full vocabulary avoids forcing unrelated speech into a tiny wake grammar.
        self.recognizer.SetWords(True)
        self.recognizer.SetPartialWords(True)
        self.threshold = 1 - config.activation.wake_word_sensitivity
        self.stop_threshold = config.termination.local_stop_confidence
        self.name = config.agent.name
        self.lock = threading.RLock()

    def reset(self):
        # A canceled to_thread await does not kill its native decoder call.
        # Serialize resets with decoding, including cancellation cleanup.
        with self.lock:
            self.recognizer.Reset()

    def feed(self, pcm: bytes, *, active: bool) -> str | None:
        with self.lock:
            return self._feed(pcm, active=active)

    def _feed(self, pcm: bytes, *, active: bool) -> str | None:
        final = self.recognizer.AcceptWaveform(pcm)
        result = json.loads(self.recognizer.Result() if final else self.recognizer.PartialResult())
        words = result.get("result" if final else "partial_result", [])
        if not words:
            return None
        text = normalize(" ".join(word["word"] for word in words))
        confidence = min(word.get("conf", 0) for word in words)
        if active:
            if confidence >= self.stop_threshold and is_stop_command(text, self.name):
                self.reset()
                return "stop"
        elif text == self.phrase and confidence >= self.threshold:
            self.reset()
            return "wake"
        return None

