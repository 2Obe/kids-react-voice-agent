import asyncio
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as NS

from config_loader import load_config
from usage_tracker import atomic_json

ROOT = Path(__file__).resolve().parents[1]


def config_at(path):
    for filename in ("config.yaml", "pricing.yaml", "system_prompt.md", "control.json"):
        shutil.copyfile(ROOT / filename, path / filename)
    config = load_config(path / "config.yaml")
    config.privacy.child_mode_enabled = False
    config.administration.control_path = "control.json"
    config.administration.usage_path = "state/usage.json"
    config.privacy.adult_testing_enabled = True
    config.privacy.adult_terms_verified = True
    config.privacy.paid_service_verified = True
    config.privacy.data_retention_verified = True
    config.audio.hardware_aec_verified = True
    config.activation.activation_cooldown_seconds = 0
    atomic_json(path / "control.json", {"enabled": True, "microphone_muted": False})
    return config


def metadata(*, input_audio=10, output_audio=20, input_text=5, output_text=2,
             thoughts=0, cached=0, tool=0):
    def details(text, audio):
        return [NS(modality="TEXT", token_count=text), NS(modality="AUDIO", token_count=audio)]
    return NS(prompt_token_count=input_audio + input_text,
              response_token_count=output_audio + output_text,
              prompt_tokens_details=details(input_text, input_audio),
              response_tokens_details=details(output_text, output_audio),
              thoughts_token_count=thoughts, cached_content_token_count=cached,
              tool_use_prompt_token_count=tool,
              total_token_count=input_audio + input_text + output_audio + output_text + thoughts + tool)


def message(**fields):
    values = dict(usage_metadata=None, tool_call=None, go_away=None, server_content=None)
    values.update(fields)
    return NS(**values)


def content(**fields):
    values = dict(input_transcription=None, interrupted=False, model_turn=None, turn_complete=False)
    values.update(fields)
    return NS(**values)


class Audio:
    def __init__(self):
        self.frames = asyncio.Queue()
        self.output = []
        self.cleared = 0
        self.speaking = False
        self.farewells = 0
        self.chimes = []
    async def read(self):
        return await self.frames.get()
    def discard_input(self):
        while not self.frames.empty():
            self.frames.get_nowait()
    def clear(self):
        self.cleared += 1
        self.speaking = False
    def enqueue(self, pcm):
        self.output.append(pcm)
        self.speaking = True
    async def farewell(self, path):
        self.farewells += 1
    async def chime(self, *, ready=True, wait=True):
        self.chimes.append(ready)


class Detector:
    def __init__(self, event=None):
        self.event = event
    def reset(self):
        pass
    def feed(self, pcm, *, active):
        event, self.event = self.event, None
        return event


class Client:
    def __init__(self):
        self.opens = self.closes = self.greetings = 0
        self.sent = []
        self.queue = asyncio.Queue()
        self.entered = asyncio.Event()
        self.network_error = False
    def prepare(self, config):
        pass
    async def wait_network(self, config):
        if self.network_error:
            raise OSError("private credential-like error must never appear in logs")
    @asynccontextmanager
    async def connect(self, config):
        self.opens += 1
        self.entered.set()
        try:
            yield self
        finally:
            self.closes += 1
    async def greet(self):
        self.greetings += 1
    async def send_audio(self, pcm):
        self.sent.append(pcm)
    async def messages(self):
        while True:
            value = await self.queue.get()
            if isinstance(value, Exception):
                raise value
            yield value


async def until(predicate):
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(0.005)
