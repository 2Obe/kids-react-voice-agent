"""Owns microphone routing, state transitions and every session lifetime."""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from enum import StrEnum

from audio_manager import AudioError
from safety_manager import GateClosed, SafetyManager
from wake_word_detector import is_stop_command

LOG = logging.getLogger("voice_agent")


def failure_details(exc):
    """Return only fixed local codes or numeric provider codes, never messages."""
    if isinstance(exc, AudioError):
        return "audio_error", exc.reason
    code = getattr(exc, "code", None)
    if type(code) is int and 100 <= code <= 5999:
        return "network_or_api_error", code
    if isinstance(exc, TimeoutError):
        return "network_or_api_error", "timeout"
    return "network_or_api_error", "unavailable"


class State(StrEnum):
    STARTING = "starting"
    STANDBY = "standby"
    CONNECTING = "connecting"
    GREETING = "greeting"
    LISTENING = "listening"
    PROCESSING = "processing"
    SPEAKING = "speaking"
    DISCONNECTING = "disconnecting"


class SessionManager:
    def __init__(self, config, audio, detector, client, usage, *, reload_config=None, monotonic=None):
        self.config = config
        self.audio = audio
        self.detector = detector
        self.client = client
        self.usage = usage
        self.reload_config = reload_config
        self.clock = monotonic or time.monotonic
        self.shutdown = asyncio.Event()
        self.stop = asyncio.Event()
        self.state = State.STARTING
        self.reason = ""
        self.active = False
        self.greeted = False
        self.connection = None
        self.last_activity = self.last_report = self.clock()
        self.started = self.clock()
        self.uncertain = False
        self.transcript = ""
        self.error_type = "none"
        self.error_code = "none"
        self.error_stage = "none"

    def transition(self, state):
        if state != self.state:
            self.state = state
            LOG.info("state=%s", state.value)

    def request_stop(self, reason):
        if not self.stop.is_set():
            self.reason = reason
            self.active = False  # The sender checks this before every network write.
            self.audio.clear()
            self.transition(State.DISCONNECTING)
            self.stop.set()

    def request_shutdown(self):
        self.shutdown.set()
        self.request_stop("service_shutdown")

    def check_gates(self):
        SafetyManager(self.config).check()
        self.usage.check()

    def should_reconnect(self):
        return (self.config.activation.mode == "automatic"
                and self.config.network.reconnect_enabled
                and not self.shutdown.is_set()
                and self.reason in {"provider_session_limit", "network_or_api_error"}
                and self.clock() - self.last_activity < self.config.conversation.inactivity_timeout_seconds)

    async def run(self):
        automatic = self.config.activation.mode == "automatic"
        resume = False
        startup_announced = False
        self.transition(State.STANDBY)
        retry_delay = self.config.network.reconnect_initial_delay_seconds
        while not self.shutdown.is_set():
            self.usage.flush()  # Retry deferred checkpoints during standby too.
            if self.reload_config:
                try:
                    updated = self.reload_config()
                    # Audio devices, wake models and ledger paths require a service
                    # restart; never silently apply their YAML to old resources.
                    if self.restart_settings(updated) != self.restart_settings(self.config):
                        raise RuntimeError("configuration_requires_service_restart")
                    self.config = updated
                    self.usage.config = self.config
                except Exception:
                    LOG.warning("configuration_invalid")
                    await self.pause(1)
                    continue
            try:
                self.check_gates()
            except GateClosed as exc:
                # Local standby continues without creating any Google SDK client.
                if str(exc) != self.reason:
                    self.reason = str(exc)
                    LOG.info("gate=%s", self.reason)
                self.detector.reset()
                self.audio.discard_input()
                await self.pause(0.25)
                continue
            if not startup_announced:
                await self.audio.chime()
                self.audio.discard_input()
                self.detector.reset()
                startup_announced = True
            # Backoff or a closed gate must not extend the user inactivity window.
            if resume and self.clock() - self.last_activity >= self.config.conversation.inactivity_timeout_seconds:
                automatic = resume = False
            if not automatic:
                pcm = await self.audio.read()
                if self.shutdown.is_set():
                    break
                event = await asyncio.to_thread(self.detector.feed, pcm, active=False)
                if event != "wake":
                    continue
                await self.audio.chime()
                resume = False
            success = await self.converse(resume=resume)
            automatic = resume = self.should_reconnect()
            if automatic:
                await self.pause(retry_delay)
            retry_delay = (min(retry_delay * 2, self.config.network.reconnect_max_delay_seconds)
                           if automatic and not success else self.config.network.reconnect_initial_delay_seconds)

    async def pause(self, seconds):
        try:
            await asyncio.wait_for(self.shutdown.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def converse(self, *, resume=False) -> bool:
        if not resume:
            self.last_activity = self.clock()
        self.stop.clear()
        self.reason = ""
        self.uncertain = False
        self.transcript = ""
        self.error_type = "none"
        self.error_code = "none"
        self.error_stage = "preparation"
        self.detector.reset()
        self.audio.discard_input()  # Never forward wake/standby audio.
        self.check_gates()
        self.transition(State.CONNECTING)
        connected = False
        tasks = []
        try:
            self.client.prepare(self.config)
            self.error_stage = "connectivity"
            await self.client.wait_network(self.config)
            self.check_gates()
            if self.shutdown.is_set():
                return False
            # Opening the socket may already incur prompt costs: persist before it.
            self.usage.begin()
            self.error_stage = "connecting"
            async with self.client.connect(self.config) as connection:
                connected = True
                self.connection = connection
                self.check_gates()
                if self.shutdown.is_set():
                    self.request_stop("service_shutdown")
                    return True
                self.active = True
                self.started = self.last_report = self.clock()
                self.audio.discard_input()  # Drop all audio captured during handshake.
                greeting = self.config.conversation.automatic_greeting and not self.greeted
                if greeting:
                    self.transition(State.GREETING)
                else:
                    self.transition(State.LISTENING)
                tasks = [asyncio.create_task(self.send(connection), name="microphone_sender"),
                         asyncio.create_task(self.receive(connection), name="gemini_receiver"),
                         asyncio.create_task(self.monitor(), name="session_monitor"),
                         asyncio.create_task(self.stop.wait(), name="stop_waiter")]
                try:
                    if greeting:
                        tasks.append(asyncio.create_task(self.greet(connection), name="greeting_sender"))
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        if not task.cancelled() and task.exception() is not None:
                            self.error_stage = task.get_name()
                            raise task.exception()
                except GateClosed as exc:
                    self.request_stop(str(exc))
                    raise
                except Exception as exc:
                    reason, _ = failure_details(exc)
                    self.request_stop(reason)
                    raise
                finally:
                    self.request_stop(self.reason or "connection_closed")
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except GateClosed as exc:
            self.request_stop(str(exc))
        except asyncio.CancelledError:
            self.uncertain = connected
            self.request_stop("service_shutdown")
            raise
        except Exception as exc:
            self.uncertain = self.usage.active
            # Do not log SDK exception text, URLs, credentials or response content.
            reason, self.error_code = failure_details(exc)
            self.error_type = type(exc).__name__
            LOG.warning("session_error type=%s code=%s stage=%s",
                        self.error_type, self.error_code, self.error_stage)
            self.request_stop(reason)
        finally:
            self.request_stop(self.reason or "connection_closed")
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            self.connection = None
            self.audio.clear()
            self.usage.finish(uncertain=self.uncertain)
            if self.config.logging.log_api_usage:
                LOG.info("session_end reason=%s estimated_usd=%s error_type=%s error_code=%s error_stage=%s",
                         self.reason, self.usage.session_cost, self.error_type, self.error_code,
                         self.error_stage if self.error_type != "none" else "none")
            if (self.config.termination.farewell_message_enabled and self.reason == "voice_stop"
                    and not self.shutdown.is_set()):
                await self.audio.farewell(self.config.path(self.config.termination.farewell_audio_path))
            if connected and not self.shutdown.is_set() and not self.should_reconnect():
                with suppress(AudioError):
                    await self.audio.chime(ready=False)
            await self.pause(self.config.activation.activation_cooldown_seconds)
            self.audio.discard_input()
            self.detector.reset()
            self.transcript = ""
            self.transition(State.STANDBY)
        return connected

    async def greet(self, connection):
        await connection.greet()
        self.greeted = True
        # A completed greeting write is not a completed conversation. Keeping
        # this task pending also lets failures participate in session cleanup.
        await self.stop.wait()

    async def send(self, connection):
        while self.active:
            pcm = await self.audio.read()
            if not self.config.conversation.allow_interruptions and self.audio.speaking:
                self.detector.reset()
                continue
            event = await asyncio.to_thread(self.detector.feed, pcm, active=True)
            if event == "stop" and self.config.termination.local_stop_detection_enabled:
                self.request_stop("voice_stop")
                return
            if not self.active:
                return
            # Hardware AEC permits full duplex. Half duplex discards input during
            # playback and its echo tail; it cannot support barge-in.
            SafetyManager(self.config).check()
            await connection.send_audio(pcm)

    async def receive(self, connection):
        async for message in connection.messages():
            if not self.active:
                return
            if message.usage_metadata:
                if self.usage.record(message.usage_metadata):
                    self.last_report = self.clock()
                self.usage.check()
            if message.tool_call:
                calls = message.tool_call.function_calls or []
                if any(call.name == "end_conversation" for call in calls):
                    self.request_stop("voice_stop")
                    return  # Close instead of a tool response that could restart speech.
                self.request_stop("unsupported_tool")
                return
            if message.go_away:
                self.request_stop("provider_session_limit")
                return  # No persistent memory or session-resumption handles.
            content = message.server_content
            if not content:
                continue
            if content.input_transcription and content.input_transcription.text:
                fragment = content.input_transcription.text
                self.transcript = (self.transcript + fragment)[-512:]
                self.last_activity = self.clock()
                self.transition(State.PROCESSING)
                if is_stop_command(self.transcript, self.config.agent.name) or is_stop_command(fragment, self.config.agent.name):
                    self.request_stop("voice_stop")
                    return
            if content.interrupted:
                self.audio.clear()
                self.last_activity = self.clock()
                self.transition(State.LISTENING)
                continue
            if content.model_turn:
                for part in content.model_turn.parts or []:
                    if part.inline_data and part.inline_data.data:
                        if not part.inline_data.mime_type.startswith("audio/pcm"):
                            raise ValueError("unsupported_output_audio")
                        self.audio.enqueue(part.inline_data.data)
                        self.transition(State.SPEAKING)
            if content.turn_complete:
                self.transcript = ""
                if not self.audio.speaking:
                    self.transition(State.LISTENING)

    async def monitor(self):
        while self.active:
            if self.shutdown.is_set():
                self.request_stop("service_shutdown")
                return
            if self.reload_config:
                try:
                    updated = self.reload_config()
                    # Restart-only fields must not change under open audio streams.
                    if updated.model_dump() != self.config.model_dump():
                        self.request_stop("configuration_changed")
                        return
                except Exception:
                    self.request_stop("configuration_invalid")
                    return
            self.check_gates()
            self.usage.tick()
            now = self.clock()
            if now - self.started >= self.config.conversation.max_session_minutes * 60:
                self.request_stop("session_duration_limit")
            elif now - self.last_activity >= self.config.conversation.inactivity_timeout_seconds:
                self.request_stop("inactivity_timeout")
            elif now - self.last_report >= self.config.budget.usage_report_timeout_seconds:
                self.usage.mark_unknown()
                self.request_stop("usage_reporting_timeout")
            elif self.state == State.SPEAKING and not self.audio.speaking:
                self.transition(State.LISTENING)
            await asyncio.sleep(0.25)

    @staticmethod
    def restart_settings(config):
        return (config.audio.model_dump(), config.activation.model_dump(),
                config.status_led.model_dump(), config.administration.model_dump(),
                config.budget.timezone, config.budget.pricing_path)
