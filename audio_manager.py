"""Bounded in-memory PCM streams. No audio files are created."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
import wave
from contextlib import suppress
from collections import deque

# PortAudio reads this when sounddevice first initializes its device list.
# USB devices may need conversion from 16 kHz capture / 24 kHz playback.
if sys.platform.startswith("linux"):
    os.environ.setdefault("PA_ALSA_PLUGHW", "1")

INPUT_RATE = 16000
OUTPUT_RATE = 24000
INPUT_FRAMES = 1280  # 80 ms, also suitable for local recognition.
LOG = logging.getLogger("voice_agent")
CALLBACK_FLAGS = ("input_underflow", "input_overflow", "output_underflow",
                  "output_overflow", "priming_output")


class AudioError(RuntimeError):
    """Fixed local failure codes; safe to log without audio or device content."""
    REASONS = {"audio_callback_failure", "microphone_stalled", "input_stream_stopped",
               "output_stream_stopped", "playback_buffer_limit", "invalid_pcm"}

    def __init__(self, reason):
        if reason not in self.REASONS:
            raise ValueError("Unknown local audio failure code")
        self.reason = reason
        super().__init__(reason)


class AudioManager:
    def __init__(self, config):
        self.config = config
        self.capture = deque(maxlen=5)
        self.playback = bytearray()
        self.lock = threading.Lock()
        self.error = False
        self.callback_counts = {flag: 0 for flag in CALLBACK_FLAGS}
        self.last_status_report = 0.0
        self.last_capture = time.monotonic()
        self.last_output = 0.0
        self.input = self.output = None
        self.led = None

    def _capture(self, data, frames, timing, status):
        with self.lock:
            self._status(status)
            self.capture.append(bytes(data))
            self.last_capture = time.monotonic()

    def _play(self, out, frames, timing, status):
        size = len(out)
        with self.lock:
            self._status(status)
            chunk = bytes(self.playback[:size])
            del self.playback[:size]
            if chunk:
                self.last_output = time.monotonic()
        out[:] = chunk + b"\x00" * (size - len(chunk))

    def _status(self, status):
        # Called under the callback lock. Known PortAudio flags report gaps or
        # startup priming, not a dead device. Never log from this realtime thread.
        if not status:
            return
        known = False
        for flag in CALLBACK_FLAGS:
            if getattr(status, flag, False):
                self.callback_counts[flag] += 1
                known = True
        if not known:
            self.error = True

    def check_health(self):
        if self.error:
            raise AudioError("audio_callback_failure")
        if time.monotonic() - self.last_capture > 3:
            raise AudioError("microphone_stalled")
        for stream, reason in ((self.input, "input_stream_stopped"),
                               (self.output, "output_stream_stopped")):
            if stream is not None and not stream.active:
                raise AudioError(reason)

    def report_status(self):
        now = time.monotonic()
        if now - self.last_status_report < 5:
            return
        with self.lock:
            counts = dict(self.callback_counts)
            for flag in CALLBACK_FLAGS:
                self.callback_counts[flag] = 0
        self.last_status_report = now
        if any(counts.values()):
            LOG.warning("audio_buffer_warning input_underflow=%d input_overflow=%d "
                        "output_underflow=%d output_overflow=%d priming_output=%d",
                        *(counts[flag] for flag in CALLBACK_FLAGS))

    def start(self):
        import sounddevice as sd
        def device(value):
            return None if value == "default" else value
        a = self.config.audio
        try:
            self.output = sd.RawOutputStream(device=device(a.output_device), samplerate=OUTPUT_RATE,
                channels=1, dtype="int16", blocksize=0, callback=self._play, latency=a.latency_seconds)
            self.input = sd.RawInputStream(device=device(a.input_device), samplerate=INPUT_RATE,
                channels=1, dtype="int16", blocksize=INPUT_FRAMES, callback=self._capture,
                latency=a.latency_seconds)
            if self.config.status_led.enabled:
                from gpiozero import LED
                self.led = LED(self.config.status_led.gpio_pin)
                self.led.on()  # Lit whenever the microphone is open, including standby.
            self.output.start()
            self.input.start()
        except BaseException:
            self.close()
            raise

    async def read(self) -> bytes:
        while True:
            self.check_health()
            self.report_status()
            with self.lock:
                if self.capture:
                    return self.capture.popleft()
            await asyncio.sleep(0.01)

    def discard_input(self):
        with self.lock:
            self.capture.clear()

    def enqueue(self, pcm: bytes):
        import numpy as np
        if len(pcm) % 2:
            raise AudioError("invalid_pcm")
        samples = np.frombuffer(pcm, dtype="<i2")
        scaled = (samples.astype(np.float32) * self.config.audio.output_volume).astype("<i2").tobytes()
        with self.lock:
            if len(self.playback) + len(scaled) > OUTPUT_RATE * 2 * self.config.audio.max_playback_buffer_seconds:
                raise AudioError("playback_buffer_limit")
            self.playback.extend(scaled)

    @property
    def speaking(self) -> bool:
        with self.lock:
            return bool(self.playback) or time.monotonic() - self.last_output < 0.25

    def clear(self):
        with self.lock:
            self.playback.clear()
            self.last_output = 0

    async def farewell(self, path):
        with wave.open(str(path), "rb") as handle:
            self.enqueue(handle.readframes(handle.getnframes()))
        while self.speaking:
            await asyncio.sleep(0.02)

    async def chime(self, *, ready=True, wait=True):
        import numpy as np
        t = np.arange(int(OUTPUT_RATE * 0.3)) / OUTPUT_RATE
        envelope = np.minimum(t / 0.01, 1) * np.exp(-12 * t)
        notes = (660, 880) if ready else (660, 440)
        samples = np.concatenate([(np.sin(2 * np.pi * hz * t)
                                   + 0.25 * np.sin(4 * np.pi * hz * t)) * envelope
                                  for hz in notes])
        self.enqueue((samples * 5000).astype("<i2").tobytes())
        while wait and self.speaking:
            self.check_health()
            await asyncio.sleep(0.02)

    def close(self):
        self.clear()
        for stream in (self.input, self.output):
            if stream is not None:
                with suppress(Exception):
                    stream.abort()
                with suppress(Exception):
                    stream.close()
        self.input = self.output = None
        if self.led is not None:
            self.led.off()
            self.led.close()
            self.led = None

