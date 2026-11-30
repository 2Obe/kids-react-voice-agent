"""The only cloud interface: official Google Gen AI Live SDK over TLS."""
from __future__ import annotations

import asyncio
import os
import stat
from contextlib import asynccontextmanager

from config_loader import Config

END_TOOL = {"name": "end_conversation", "description":
    "End the conversation immediately when the user asks to stop or says goodbye. "
    "No external effects. Never ask the user to continue.",
    "parameters": {"type": "OBJECT", "properties": {}}}


def live_config(config: Config) -> dict:
    prompt = (config.prompt() + "\nDein Name ist " + config.agent.name +
              f". Zielalter: {config.agent.target_age_min} bis {config.agent.target_age_max}. "
              "Sprich Deutsch. Bei einem Beendigungswunsch sofort end_conversation aufrufen.")
    return {
        "response_modalities": ["AUDIO"],
        "system_instruction": prompt,
        "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": config.google.voice}}},
        "input_audio_transcription": {},
        "tools": [{"function_declarations": [END_TOOL]}],
        "realtime_input_config": {
            "automatic_activity_detection": {"disabled": False, "silence_duration_ms": 2000,
                                             "prefix_padding_ms": 300},
            "activity_handling": ("START_OF_ACTIVITY_INTERRUPTS" if config.conversation.allow_interruptions
                                  else "NO_INTERRUPTION"),
        },
        "context_window_compression": {"sliding_window": {}},
    }


def load_credentials(config: Config):
    from dotenv import load_dotenv
    env_file = config.base_dir / ".env"
    if env_file.exists():
        if os.name == "posix" and stat.S_IMODE(env_file.stat().st_mode) & 0o077:
            raise ValueError("Credential file must have mode 600 or more restrictive")
        load_dotenv(env_file, override=False)
    if not os.environ.get(config.google.api_key_env, "").strip():
        raise ValueError("Configured Google API key environment variable is empty")


class LiveConnection:
    def __init__(self, session):
        self.session = session

    async def send_audio(self, pcm):
        from google.genai import types
        await self.session.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))

    async def greet(self):
        await self.session.send_client_content(turns={"role": "user", "parts": [{"text":
            "Begrüße mich jetzt kurz auf Deutsch und warte dann auf meine Frage."}]}, turn_complete=True)

    async def messages(self):
        while True:
            received = False
            async for message in self.session.receive():
                received = True
                yield message
            if not received:
                raise ConnectionError("gemini_connection_closed")

    async def close(self):
        await self.session.close()  # Closing cancels generation; no invented cancel API.


class GeminiLiveClient:
    def prepare(self, config: Config):
        from google.genai import types
        load_credentials(config)
        types.LiveConnectConfig(**live_config(config))

    async def wait_network(self, config: Config):
        # Connectivity probe only after activation; no API request or audio.
        async with asyncio.timeout(config.network.connection_timeout_seconds):
            reader, writer = await asyncio.open_connection("generativelanguage.googleapis.com", 443)
            writer.close()
            await writer.wait_closed()

    @asynccontextmanager
    async def connect(self, config: Config):
        from google import genai
        from google.genai import types
        load_credentials(config)
        # Explicit key/provider prevent ambient Vertex settings from selecting another service.
        client = genai.Client(api_key=os.environ[config.google.api_key_env], vertexai=False,
                              http_options=types.HttpOptions(api_version="v1beta"))
        context = client.aio.live.connect(model=config.google.model,
                                         config=types.LiveConnectConfig(**live_config(config)))
        entered = False
        try:
            async with asyncio.timeout(config.network.connection_timeout_seconds):
                session = await context.__aenter__()
                entered = True
            yield LiveConnection(session)
        finally:
            try:
                if entered:
                    async with asyncio.timeout(3):
                        await context.__aexit__(None, None, None)
            finally:
                await client.aio.aclose()

