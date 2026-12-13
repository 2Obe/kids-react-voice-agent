import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from google.genai import types
from google.genai.errors import APIError
from unittest.mock import patch

from audio_manager import AudioError
from safety_manager import GateClosed
from session_manager import SessionManager, State
from tests.helpers import Audio, Client, Detector, config_at, content, message, metadata, until
from usage_tracker import UsageTracker, atomic_json


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = config_at(Path(self.temp.name))
        # Keep short, explicit limits for tests independent of deployment defaults.
        self.config.activation.mode = "wake_word"
        self.config.conversation.max_session_minutes = 20
        self.config.conversation.inactivity_timeout_seconds = 60
        self.config.budget.usage_report_timeout_seconds = 60
        self.audio, self.detector, self.client = Audio(), Detector(), Client()
        self.usage = UsageTracker(self.config)
        self.clock = 100.0
        self.manager = SessionManager(self.config, self.audio, self.detector, self.client,
                                      self.usage, monotonic=lambda: self.clock)
        self.task = None

    async def asyncTearDown(self):
        self.manager.request_shutdown()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def start(self):
        self.task = asyncio.create_task(self.manager.converse())
        await until(lambda: self.manager.active)
        await self.report()

    async def report(self):
        await self.client.queue.put(message(usage_metadata=metadata()))
        await until(lambda: self.usage.reported)

    async def finish(self):
        await asyncio.wait_for(self.task, timeout=2)
        self.assertEqual(self.manager.state, State.STANDBY)
        self.assertEqual(self.client.closes, 1)
        self.assertFalse(self.manager.active)
        self.assertFalse(self.usage.active)

    async def test_standby_has_no_google_session_or_transmission(self):
        self.task = asyncio.create_task(self.manager.run())
        await asyncio.sleep(.03)
        self.assertEqual(self.client.opens, 0)
        self.assertEqual(self.client.sent, [])
        self.assertEqual(self.client.greetings, 0)
        self.manager.request_shutdown()
        # read may wait for a frame; real microphone callbacks supply continuously.
        await self.audio.frames.put(b"standby")
        await asyncio.wait_for(self.task, 2)
        self.assertEqual(self.audio.chimes, [True])

    async def test_ready_chime_waits_until_gates_open(self):
        self.config.privacy.data_retention_verified = False
        self.task = asyncio.create_task(self.manager.run())
        await asyncio.sleep(.03)
        self.assertEqual(self.audio.chimes, [])
        self.config.privacy.data_retention_verified = True
        await until(lambda: bool(self.audio.chimes))
        self.assertEqual(self.audio.chimes, [True])

    async def test_function_stop_closes_clears_and_cannot_execute_external_tools(self):
        await self.start()
        await self.client.queue.put(message(tool_call=NS(function_calls=[NS(name="end_conversation")]),
                                           server_content=content(model_turn=NS(parts=[NS(inline_data=NS(data=b"do not play", mime_type="audio/pcm;rate=24000"))]))))
        await self.finish()
        self.assertEqual(self.manager.reason, "voice_stop")
        self.assertEqual(self.audio.output, [])
        self.assertGreater(self.audio.cleared, 0)

    async def test_streams_only_new_frames_and_returns_after_voice_stop(self):
        await self.audio.frames.put(b"standby private audio")
        await self.start()
        await self.audio.frames.put(b"active pcm")
        await until(lambda: bool(self.client.sent))
        self.assertEqual(self.client.sent, [b"active pcm"])
        await self.client.queue.put(message(server_content=content(input_transcription=NS(text="Stopp."))))
        await self.finish()
        self.assertEqual(self.manager.reason, "voice_stop")

    async def test_local_stop_works_without_remote_response(self):
        await self.start()
        self.detector.event = "stop"
        await self.audio.frames.put(b"local stop pcm")
        await self.finish()
        self.assertEqual(self.client.sent, [])
        self.assertEqual(self.manager.reason, "voice_stop")

    async def test_barge_in_discards_playback_and_processes_multiple_audio_parts(self):
        await self.start()
        parts = [NS(inline_data=NS(data=value, mime_type="audio/pcm;rate=24000")) for value in (b"a", b"b")]
        await self.client.queue.put(message(server_content=content(model_turn=NS(parts=parts))))
        await until(lambda: len(self.audio.output) == 2)
        count = self.audio.cleared
        await self.client.queue.put(message(server_content=content(interrupted=True)))
        await until(lambda: self.audio.cleared > count)
        self.assertEqual(self.manager.state, State.LISTENING)
        self.manager.request_stop("voice_stop")
        await self.finish()

    async def test_timeout_and_duration_conditions(self):
        await self.start()
        self.clock += 61
        await self.finish()
        self.assertEqual(self.manager.reason, "inactivity_timeout")

    async def test_session_limit(self):
        await self.start()
        self.clock += 1201
        await self.finish()
        self.assertEqual(self.manager.reason, "session_duration_limit")

    async def test_administration_revocation_stops_existing_session(self):
        await self.start()
        atomic_json(self.config.path(self.config.administration.control_path), {"enabled": False, "microphone_muted": False})
        await self.finish()
        self.assertEqual(self.manager.reason, "administrative_stop")

    async def test_privacy_gates_are_checked_before_socket_creation(self):
        self.config.privacy.data_retention_verified = False
        with self.assertRaises(GateClosed):
            await self.manager.converse()
        self.assertEqual(self.client.opens, 0)

    async def test_budget_limit_stops_before_audio_in_same_message(self):
        await self.start()
        await self.client.queue.put(message(usage_metadata=metadata(output_audio=1_000_000),
            server_content=content(model_turn=NS(parts=[NS(inline_data=NS(data=b"blocked", mime_type="audio/pcm"))]))))
        await self.finish()
        self.assertEqual(self.manager.reason, "budget_limit")
        self.assertEqual(self.audio.output, [])

    async def test_provider_go_away_returns_to_standby(self):
        await self.start()
        await self.client.queue.put(message(go_away=NS(time_left="10s")))
        await self.finish()
        self.assertEqual(self.manager.reason, "provider_session_limit")

    async def test_network_failure_marks_usage_unknown_and_does_not_log_error_contents(self):
        await self.start()
        with self.assertLogs("voice_agent", level="WARNING") as captured:
            await self.client.queue.put(RuntimeError("secret request content"))
            await self.finish()
        self.assertNotIn("secret request content", " ".join(captured.output))
        self.assertTrue(self.usage.data["unknown_usage"])

    async def test_preconnection_network_failure_can_retry_without_unknown_charge(self):
        self.client.network_error = True
        result = await self.manager.converse()
        self.assertFalse(result)
        self.assertFalse(self.usage.data["unknown_usage"])
        self.assertEqual(self.client.opens, 0)

    async def test_shutdown_stops_transmission(self):
        await self.start()
        self.manager.request_shutdown()
        await self.audio.frames.put(b"never send")
        await self.finish()
        self.assertEqual(self.client.sent, [])

    async def test_automatic_activation_happens_once(self):
        self.config.activation.mode = "automatic"
        self.task = asyncio.create_task(self.manager.run())
        await until(lambda: self.manager.active)
        await self.report()
        await self.client.queue.put(message(tool_call=NS(function_calls=[NS(name="end_conversation")])))
        await until(lambda: self.manager.state == State.STANDBY)
        await asyncio.sleep(.05)
        self.assertEqual(self.client.opens, 1)
        self.assertEqual(self.audio.chimes, [True, False])
        self.detector.event = "wake"
        await self.audio.frames.put(b"Hey Frieda")
        await until(lambda: self.manager.active)
        self.assertEqual(self.client.opens, 2)
        self.assertEqual(self.audio.chimes, [True, False, True])
        await self.report()
        self.manager.request_stop("voice_stop")
        await until(lambda: self.manager.state == State.STANDBY)
        self.assertEqual(self.audio.chimes, [True, False, True, False])

    def automatic_listening(self):
        self.config.activation.mode = "automatic"
        self.config.conversation.inactivity_timeout_seconds = 1800
        self.config.conversation.max_session_minutes = 60
        self.config.budget.usage_report_timeout_seconds = 1800
        self.config.network.reconnect_initial_delay_seconds = 0.01

    async def test_automatic_start_sleeps_after_thirty_minutes_then_wake_listens_without_greeting(self):
        self.automatic_listening()
        self.task = asyncio.create_task(self.manager.run())
        await until(lambda: self.client.greetings == 1)
        self.assertEqual(self.audio.chimes, [True])
        await self.report()
        self.clock += 1799
        await asyncio.sleep(.3)
        self.assertTrue(self.manager.active)
        self.clock += 1
        await until(lambda: self.manager.state == State.STANDBY)
        self.assertEqual(self.manager.reason, "inactivity_timeout")
        await self.audio.frames.put(b"ordinary speech")
        await asyncio.sleep(.05)
        self.assertEqual(self.client.opens, 1)
        self.detector.event = "wake"
        await self.audio.frames.put(b"Hey Frieda")
        await until(lambda: self.manager.active)
        self.assertEqual(self.manager.state, State.LISTENING)
        self.assertEqual(self.client.opens, 2)
        self.assertEqual(self.client.greetings, 1)
        self.assertEqual(self.manager.last_activity, self.clock)
        self.assertEqual(self.audio.chimes, [True, False, True])

    async def test_automatic_reconnect_keeps_idle_deadline_and_cues_listening_without_greeting(self):
        self.automatic_listening()
        self.task = asyncio.create_task(self.manager.run())
        await until(lambda: self.client.greetings == 1)
        await self.report()
        initial_activity = self.manager.last_activity
        self.clock += 600
        await self.client.queue.put(message(go_away=NS(time_left="10s")))
        await until(lambda: self.client.opens == 2 and self.manager.active)
        self.assertEqual(self.manager.last_activity, initial_activity)
        self.assertEqual(self.client.greetings, 1)
        self.assertEqual(self.audio.chimes, [True, True])
        self.assertEqual(self.manager.state, State.LISTENING)
        self.clock += 1200
        await until(lambda: self.manager.state == State.STANDBY)
        self.assertEqual(self.manager.reason, "inactivity_timeout")
        await asyncio.sleep(.05)
        self.assertEqual(self.client.opens, 2)

    async def test_failed_automatic_reconnect_cannot_extend_idle_deadline(self):
        self.automatic_listening()
        with patch.object(self.client, "wait_network", wraps=self.client.wait_network) as network:
            self.task = asyncio.create_task(self.manager.run())
            await until(lambda: self.client.greetings == 1)
            self.clock += 1700
            self.client.network_error = True
            with self.assertLogs("voice_agent", level="WARNING"):
                await self.client.queue.put(message(go_away=NS(time_left="10s")))
                await until(lambda: network.call_count >= 2)
                self.clock += 100
                await asyncio.sleep(.3)
            self.assertEqual(self.manager.last_activity, 100)
            self.assertFalse(self.manager.active)
            self.assertEqual(self.client.opens, 1)
            self.assertEqual(self.manager.state, State.STANDBY)

    async def test_user_activity_resets_thirty_minute_idle_deadline(self):
        self.automatic_listening()
        await self.start()
        self.clock += 1700
        await self.client.queue.put(message(usage_metadata=metadata(), server_content=content(
            input_transcription=NS(text="Erzähle mir etwas."))))
        await until(lambda: self.manager.last_activity == self.clock)
        self.clock += 100
        await asyncio.sleep(.3)
        self.assertTrue(self.manager.active)
        self.clock += 1700
        await self.finish()
        self.assertEqual(self.manager.reason, "inactivity_timeout")

    async def test_automatic_listening_does_not_reopen_after_usage_limit(self):
        self.automatic_listening()
        self.task = asyncio.create_task(self.manager.run())
        await until(lambda: self.client.greetings == 1)
        self.usage.entry()["seconds"] = 3600
        await until(lambda: self.manager.state == State.STANDBY)
        await asyncio.sleep(.05)
        self.assertEqual(self.manager.reason, "daily_duration_limit")
        self.assertEqual(self.client.opens, 1)

    async def test_daily_usage_exhaustion_stops_active_session(self):
        await self.start()
        self.usage.entry()["seconds"] = 3600
        await self.finish()
        self.assertEqual(self.manager.reason, "daily_duration_limit")

    async def test_stalled_usage_reporting_blocks_future_activation(self):
        await self.start()
        self.config.conversation.inactivity_timeout_seconds = 1000
        self.clock += 61
        await self.finish()
        self.assertEqual(self.manager.reason, "usage_reporting_timeout")
        self.assertTrue(self.usage.data["unknown_usage"])

    async def test_unknown_tool_is_never_executed(self):
        await self.start()
        await self.client.queue.put(message(tool_call=NS(function_calls=[NS(name="execute_code")])))
        await self.finish()
        self.assertEqual(self.manager.reason, "unsupported_tool")

    async def test_invalid_reload_ends_active_session(self):
        await self.start()
        def invalid():
            raise ValueError("bad private configuration")
        self.manager.reload_config = invalid
        await self.finish()
        self.assertEqual(self.manager.reason, "configuration_invalid")

    async def test_speaking_does_not_reset_user_inactivity(self):
        await self.start()
        await self.client.queue.put(message(server_content=content(model_turn=NS(parts=[NS(
            inline_data=NS(data=b"speaking", mime_type="audio/pcm;rate=24000"))]))))
        await until(lambda: self.manager.state == State.SPEAKING)
        self.clock += 61
        await self.finish()
        self.assertEqual(self.manager.reason, "inactivity_timeout")

    async def test_first_wake_greets_and_later_wakes_listen(self):
        self.task = asyncio.create_task(self.manager.run())
        await until(lambda: bool(self.audio.chimes))
        self.assertEqual(self.client.greetings, 0)
        for expected_closes in (1, 2):
            self.detector.event = "wake"
            await self.audio.frames.put(b"Hey Frieda")
            await until(lambda: self.manager.active)
            await self.report()
            self.assertEqual(self.client.greetings, 1)
            self.assertEqual(self.manager.state, State.GREETING if expected_closes == 1 else State.LISTENING)
            self.manager.request_stop("voice_stop")
            await until(lambda: self.manager.state == State.STANDBY)
            self.assertEqual(self.client.opens, expected_closes)
            self.assertEqual(self.client.closes, expected_closes)

    async def test_each_reply_cues_once_after_turn_completion_and_listens_after_playback(self):
        self.config.conversation.allow_interruptions = False
        await self.start()
        initial_activity = self.manager.last_activity
        for count in (1, 2):
            await self.client.queue.put(message(server_content=content(model_turn=NS(parts=[NS(
                inline_data=NS(data=b"reply", mime_type="audio/pcm;rate=24000"))]))))
            await until(lambda: self.manager.state == State.SPEAKING)
            self.audio.speaking = False
            await asyncio.sleep(.3)
            self.assertEqual(self.manager.state, State.SPEAKING)
            self.assertEqual(len(self.audio.chimes), count - 1)
            self.audio.speaking = True
            await self.client.queue.put(message(server_content=content(turn_complete=True)))
            await until(lambda: self.manager.state == State.DRAINING)
            await self.client.queue.put(message(server_content=content(turn_complete=True)))
            await self.audio.frames.put(b"speaker echo")
            await asyncio.sleep(.03)
            self.assertEqual(self.client.sent, [])
            self.assertEqual(self.audio.chimes, [True] * count)
            self.audio.speaking = False
            await until(lambda: self.manager.state == State.LISTENING)
            self.assertEqual(self.manager.last_activity, initial_activity)
        self.manager.request_stop("voice_stop")
        await self.finish()

    async def test_greeting_survives_sparse_usage_and_plays_native_audio(self):
        self.task = asyncio.create_task(self.manager.converse())
        await until(lambda: self.client.greetings == 1)
        report = types.UsageMetadata.model_validate({
            "promptTokenCount": 500, "totalTokenCount": 500,
            "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 500}],
        })
        await self.client.queue.put(message(usage_metadata=report, server_content=content(
            model_turn=NS(parts=[NS(inline_data=NS(data=b"greeting audio", mime_type="audio/pcm;rate=24000"))]))))
        await until(lambda: bool(self.audio.output) or self.task.done())
        self.assertTrue(self.manager.active)
        self.assertEqual(self.audio.output, [b"greeting audio"])
        self.assertFalse(self.usage.data["unknown_usage"])
        self.manager.request_stop("voice_stop")
        await self.finish()

    async def test_empty_usage_does_not_reset_report_watchdog(self):
        await self.start()
        previous = self.manager.last_report
        self.clock += 10
        await self.client.queue.put(message(usage_metadata=types.UsageMetadata()))
        await self.client.queue.put(message(server_content=content(turn_complete=True)))
        await asyncio.sleep(.03)
        self.assertEqual(self.manager.last_report, previous)
        self.manager.request_stop("voice_stop")
        await self.finish()

    async def test_local_playback_failure_is_distinguished_from_network_failure(self):
        await self.start()
        with patch.object(self.audio, "enqueue", side_effect=AudioError("playback_buffer_limit")):
            with self.assertLogs("voice_agent", level="INFO") as captured:
                await self.client.queue.put(message(server_content=content(model_turn=NS(parts=[NS(
                    inline_data=NS(data=b"response", mime_type="audio/pcm;rate=24000"))]))))
                await self.finish()
        logged = " ".join(captured.output)
        self.assertEqual(self.manager.reason, "audio_error")
        self.assertIn("error_code=playback_buffer_limit", logged)
        self.assertIn("error_stage=gemini_receiver", logged)
        self.assertTrue(self.usage.data["unknown_usage"])

    async def test_provider_code_is_logged_without_error_payload(self):
        await self.start()
        with self.assertLogs("voice_agent", level="INFO") as captured:
            await self.client.queue.put(APIError(1011, {"message": "secret payload and credential"}))
            await self.finish()
        logged = " ".join(captured.output)
        self.assertEqual(self.manager.reason, "network_or_api_error")
        self.assertIn("error_code=1011", logged)
        self.assertIn("error_stage=gemini_receiver", logged)
        self.assertNotIn("secret payload", logged)
        self.assertNotIn("credential", logged)

    async def test_capture_failure_reports_microphone_sender(self):
        trigger = asyncio.Event()
        async def fail_capture(connection):
            await trigger.wait()
            raise AudioError("microphone_stalled")
        with patch.object(self.manager, "send", side_effect=fail_capture):
            await self.start()
            with self.assertLogs("voice_agent", level="INFO") as captured:
                trigger.set()
                await self.finish()
        logged = " ".join(captured.output)
        self.assertEqual(self.manager.reason, "audio_error")
        self.assertIn("error_code=microphone_stalled", logged)
        self.assertIn("error_stage=microphone_sender", logged)

    async def test_existing_unknown_usage_does_not_prevent_activation(self):
        self.usage.mark_unknown()
        await self.start()
        self.assertTrue(self.manager.active)
        self.manager.request_stop("voice_stop")
        await self.finish()
        self.assertTrue(self.usage.data["unknown_usage"])

    async def test_new_conversation_can_follow_a_failed_session_without_reconciliation(self):
        await self.start()
        with self.assertLogs("voice_agent", level="WARNING"):
            await self.client.queue.put(RuntimeError("simulated connection failure"))
            await self.finish()
        self.assertTrue(self.usage.data["unknown_usage"])
        self.task = asyncio.create_task(self.manager.converse())
        await until(lambda: self.manager.active)
        await self.report()
        self.manager.request_stop("voice_stop")
        await asyncio.wait_for(self.task, 2)
        self.assertEqual(self.client.opens, 2)
        self.assertEqual(self.client.closes, 2)

    async def test_interruption_survives_temporary_checkpoint_permission_error(self):
        await self.start()
        attempts = 0
        def temporarily_locked(path, data):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise PermissionError(13, "private filename")
            atomic_json(path, data)
        self.usage._next_save_attempt = 0
        with patch("usage_tracker.atomic_json", side_effect=temporarily_locked):
            with self.assertLogs("voice_agent", level="WARNING") as captured:
                await until(lambda: self.usage.persistence_pending)
                self.assertTrue(self.manager.active)
                cleared = self.audio.cleared
                await self.client.queue.put(message(server_content=content(interrupted=True)))
                await until(lambda: self.audio.cleared > cleared)
                self.assertTrue(self.manager.active)
                await until(lambda: not self.usage.persistence_pending)
                self.manager.request_stop("voice_stop")
                await self.finish()
        self.assertEqual(self.manager.reason, "voice_stop")
        self.assertIn("usage_checkpoint_deferred", " ".join(captured.output))
        self.assertNotIn("private filename", " ".join(captured.output))

    async def test_standby_retries_a_pending_checkpoint(self):
        self.usage.persistence_pending = True
        self.usage._next_save_attempt = 0
        with patch("usage_tracker.atomic_json", wraps=atomic_json) as write:
            self.task = asyncio.create_task(self.manager.run())
            await until(lambda: not self.usage.persistence_pending)
            self.assertGreaterEqual(write.call_count, 1)
            self.assertEqual(self.client.opens, 0)
            self.manager.request_shutdown()
            await self.audio.frames.put(b"standby frame")
            await asyncio.wait_for(self.task, 2)

