import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from google.genai import types

from config_loader import load_config
from gemini_live_client import LiveConnection, live_config
from tests.helpers import ROOT, Client, config_at, content, message, metadata


class SDKTests(unittest.IsolatedAsyncioTestCase):
    def test_live_config_is_valid_for_installed_official_sdk(self):
        config = types.LiveConnectConfig(**live_config(load_config(ROOT / "config.yaml")))
        self.assertEqual(config.response_modalities, [types.Modality.AUDIO])
        self.assertEqual(len(config.tools), 1)
        self.assertEqual(config.tools[0].function_declarations[0].name, "end_conversation")
        self.assertIsNone(config.speech_config.language_code)
        self.assertIsNone(config.session_resumption)

    async def test_receiver_continues_across_model_turns(self):
        class Session:
            turns = 0
            async def receive(self):
                self.turns += 1
                yield NS(turn=self.turns)
        connection = LiveConnection(Session())
        messages = connection.messages()
        self.assertEqual((await anext(messages)).turn, 1)
        self.assertEqual((await anext(messages)).turn, 2)
        await messages.aclose()

    async def test_adult_connection_diagnostic_requires_audio_for_success(self):
        from scripts.test_connection import check
        for audio_received in (False, True):
            with self.subTest(audio_received=audio_received), tempfile.TemporaryDirectory() as directory:
                config = config_at(Path(directory))
                client = Client()
                parts = [NS(inline_data=NS(data=b"pcm"))] if audio_received else []
                await client.queue.put(message(usage_metadata=metadata(), server_content=content(
                    model_turn=NS(parts=parts), turn_complete=True)))
                with patch("scripts.test_connection.GeminiLiveClient", return_value=client), patch("builtins.print"):
                    if audio_received:
                        await check(config)
                    else:
                        with self.assertRaises(RuntimeError):
                            await check(config)

    async def test_connection_diagnostic_refuses_child_mode_before_network(self):
        from scripts.test_connection import check
        with tempfile.TemporaryDirectory() as directory:
            config = config_at(Path(directory))
            config.privacy.child_mode_enabled = True
            with patch("scripts.test_connection.GeminiLiveClient") as client:
                with self.assertRaises(ValueError):
                    await check(config)
                client.assert_not_called()
