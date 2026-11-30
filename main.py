"""Headless entry point. SIGTERM performs the same cleanup as spoken stop."""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
from contextlib import contextmanager
from pathlib import Path

from config_loader import load_config


def configure_logging(level="INFO"):
    # SDK/network logs may include request URLs or payloads. Emit only our own
    # fixed-format status messages, regardless of library logger names.
    class ApplicationOnly(logging.Filter):
        def filter(self, record):
            return record.name == "voice_agent"
    handler = logging.StreamHandler()
    handler.addFilter(ApplicationOnly())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=level, handlers=[handler], force=True)


@contextmanager
def single_instance(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "posix":
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            import msvcrt
            handle.seek(0)
            handle.write(b"0")
            handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        yield


async def run(config_path):
    from audio_manager import AudioManager
    from gemini_live_client import GeminiLiveClient
    from session_manager import SessionManager
    from usage_tracker import UsageTracker
    from wake_word_detector import WakeWordDetector
    config = load_config(config_path)
    configure_logging(config.logging.level)
    usage_path = config.path(config.administration.usage_path)
    with single_instance(usage_path.with_suffix(".lock")):
        detector = WakeWordDetector(config)
        usage = UsageTracker(config)
        audio = AudioManager(config)
        manager = SessionManager(config, audio, detector, GeminiLiveClient(), usage,
                                 reload_config=lambda: load_config(config_path))
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, manager.request_shutdown)
            except NotImplementedError:
                signal.signal(sig, lambda *_: loop.call_soon_threadsafe(manager.request_shutdown))
        try:
            audio.start()
            work = asyncio.create_task(manager.run())
            stopped = asyncio.create_task(manager.shutdown.wait())
            try:
                await asyncio.wait([work, stopped], return_when=asyncio.FIRST_COMPLETED)
                if stopped.done() and not work.done():
                    work.cancel()  # Also interrupts DNS, handshake and backoff.
                await work
            except asyncio.CancelledError:
                if not manager.shutdown.is_set():
                    raise
            finally:
                stopped.cancel()
                work.cancel()
                await asyncio.gather(work, stopped, return_exceptions=True)
        finally:
            manager.request_shutdown()
            audio.close()
            usage.flush(force=True)


def main():
    parser = argparse.ArgumentParser(description="Offline wake word + Google Gemini Live voice agent")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    parser.add_argument("--check-config", action="store_true", help="Validate YAML/prompt/pricing without audio or network")
    args = parser.parse_args()
    configure_logging()
    try:
        if args.check_config:
            load_config(args.config)
            print("Configuration, prompt and pricing are valid. Live deployment gates were not enabled or verified.")
        else:
            asyncio.run(run(args.config.resolve()))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        # Validation errors can echo the input; never print exception contents.
        logging.getLogger("voice_agent").error("startup_or_runtime_failure type=%s", type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
