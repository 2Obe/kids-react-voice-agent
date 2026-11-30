"""Bounded in-memory PCM streams. No audio files are created."""
from __future__ import annotations

import asyncio
import threading
import time
import wave
from contextlib import suppress
from collections import deque

INPUT_RATE = 16000
OUTPUT_RATE = 24000
INPUT_FRAMES = 1280  # 80 ms, also suitable for local recognition.


class AudioManager:
    def __init__(self, config):
        self.config = config
        self.capture = deque(maxlen=5)
        self.playback = bytearray()
        self.lock = threading.Lock()
        self.error = False
        self.last_capture = time.monotonic()
        self.last_output = 0.0
        self.input = self.output = None
        self.led = None

    def _capture(self, data, frames, timing, status):
        if status:
            self.error = True
        with self.lock:
            self.capture.append(bytes(data))
            self.last_capture = time.monotonic()

    def _play(self, out, frames, timing, status):
        if status:
            self.error = True
        size = len(out)
        with self.lock:
            chunk = bytes(self.playback[:size])
            del self.playback[:size]
            if chunk:
                self.last_output = time.monotonic()
        out[:] = chunk + b"\x00" * (size - len(chunk))

    def start(self):
        import sounddevice as sd
        def device(value):
            return None if value == "default" else value
        a = self.config.audio
        try:
            self.output = sd.RawOutputStream(device=device(a.output_device), samplerate=OUTPUT_RATE,
                channels=1, dtype="int16", blocksize=480, callback=self._play, latency="low")
            self.input = sd.RawInputStream(device=device(a.input_device), samplerate=INPUT_RATE,
                channels=1, dtype="int16", blocksize=INPUT_FRAMES, callback=self._capture)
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
            if self.error or time.monotonic() - self.last_capture > 3:
                raise RuntimeError("audio_unavailable")
            with self.lock:
                if self.capture:
                    return self.capture.popleft()
            await asyncio.sleep(0.01)

    def discard_input(self):
        with self.lock:
            self.capture.clear()

    def enqueue(self, pcm: bytes):
        import numpy as np
        samples = np.frombuffer(pcm, dtype="<i2")
        scaled = (samples.astype(np.float32) * self.config.audio.output_volume).astype("<i2").tobytes()
        with self.lock:
            if len(self.playback) + len(scaled) > OUTPUT_RATE * 2 * 10:
                raise RuntimeError("playback_backpressure")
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

