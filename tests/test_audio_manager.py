import asyncio
import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS

from audio_manager import AudioError, AudioManager
from config_loader import Audio as AudioConfig, load_config
from tests.helpers import ROOT


class AudioTests(unittest.TestCase):
    def test_queued_chime_is_nonblocking_and_clear_removes_buffered_audio(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        asyncio.run(asyncio.wait_for(audio.chime(wait=False), .2))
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
        with self.assertRaisesRegex(AudioError, "playback_buffer_limit"):
            audio.enqueue(bytes(int(24000 * 2 * (audio.config.audio.max_playback_buffer_seconds + 1))))
        audio._capture(b"", 0, None, True)
        self.assertTrue(audio.error)

    def test_normal_response_burst_can_exceed_ten_seconds(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        audio.enqueue(bytes(24000 * 2 * 15))
        self.assertEqual(len(audio.playback), 24000 * 2 * 15)
        self.assertTrue(audio.speaking)
        audio.clear()
        self.assertFalse(audio.playback)

    def test_known_portaudio_status_flags_are_recoverable(self):
        import sounddevice as sd
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        capture_status = sd.CallbackFlags()
        capture_status.input_overflow = True
        audio._capture(b"pcm", 1, None, capture_status)
        playback_status = NS(output_underflow=True, priming_output=True)
        audio._play(bytearray(80), 40, None, playback_status)
        audio.check_health()
        self.assertFalse(audio.error)
        with self.assertLogs("voice_agent", level="WARNING") as captured:
            audio.report_status()
        logged = " ".join(captured.output)
        self.assertIn("input_overflow=1", logged)
        self.assertIn("output_underflow=1", logged)
        self.assertIn("priming_output=1", logged)
        self.assertTrue(all(value == 0 for value in audio.callback_counts.values()))

    def test_stalled_capture_and_stopped_streams_have_specific_codes(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        audio.input = NS(active=False)
        with self.assertRaisesRegex(AudioError, "input_stream_stopped"):
            audio.check_health()
        audio.input = NS(active=True)
        audio.output = NS(active=False)
        with self.assertRaisesRegex(AudioError, "output_stream_stopped"):
            audio.check_health()
        audio.output = NS(active=True)
        audio.last_capture -= 4
        with self.assertRaisesRegex(AudioError, "microphone_stalled"):
            audio.check_health()

    def test_malformed_pcm_has_a_specific_code(self):
        audio = AudioManager(load_config(ROOT / "config.yaml"))
        with self.assertRaisesRegex(AudioError, "invalid_pcm"):
            audio.enqueue(b"odd")

    def test_start_uses_configured_latency_and_host_selected_output_blocks(self):
        import sounddevice as sd
        config = load_config(ROOT / "config.yaml")
        config.audio.latency_seconds = 0.15
        audio = AudioManager(config)
        with patch.object(sd, "RawInputStream") as input_stream, patch.object(sd, "RawOutputStream") as output_stream:
            audio.start()
            self.assertEqual(input_stream.call_args.kwargs["latency"], 0.15)
            self.assertEqual(output_stream.call_args.kwargs["latency"], 0.15)
            self.assertEqual(output_stream.call_args.kwargs["blocksize"], 0)
            audio.close()
            input_stream.return_value.close.assert_called_once()
            output_stream.return_value.close.assert_called_once()

    def test_audio_latency_and_buffer_limits_are_validated(self):
        baseline = load_config(ROOT / "config.yaml").audio.model_dump()
        for field, value in (("latency_seconds", 0), ("latency_seconds", 2),
                             ("latency_seconds", float("nan")),
                             ("max_playback_buffer_seconds", 0),
                             ("max_playback_buffer_seconds", 301),
                             ("max_playback_buffer_seconds", float("inf"))):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                AudioConfig.model_validate({**baseline, field: value})
