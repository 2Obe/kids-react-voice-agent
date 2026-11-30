"""Explicit, gated adult-only Gemini check; sends a greeting but no microphone."""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_loader import load_config
from gemini_live_client import GeminiLiveClient
from main import configure_logging, single_instance
from safety_manager import SafetyManager
from usage_tracker import UsageTracker


async def check(config):
    if config.privacy.child_mode_enabled or not config.privacy.adult_testing_enabled:
        raise ValueError("Connection check requires explicit adult technical testing mode")
    SafetyManager(config).check()
    client = GeminiLiveClient()
    client.prepare(config)
    await client.wait_network(config)
    with single_instance(config.path(config.administration.usage_path).with_suffix(".lock")):
        usage = UsageTracker(config)
        usage.begin()
        uncertain = True
        try:
            async with asyncio.timeout(config.network.connection_timeout_seconds + 20):
                async with client.connect(config) as connection:
                    await connection.greet()
                    received_audio = False
                    async for message in connection.messages():
                        SafetyManager(config).check()
                        usage.tick()
                        if message.usage_metadata:
                            usage.record(message.usage_metadata)
                            usage.check()
                        content = message.server_content
                        if content and content.model_turn:
                            received_audio |= any(p.inline_data and p.inline_data.data
                                                  for p in content.model_turn.parts or [])
                        if content and content.turn_complete:
                            if not received_audio:
                                raise RuntimeError("No native audio response received")
                            uncertain = not usage.reported
                            print("Live handshake and native audio response received.")
                            return
        finally:
            usage.finish(uncertain=uncertain)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config.yaml"))
    parser.add_argument("--adult-live-test", action="store_true", required=True,
                        help="Acknowledge this is a billable, terms-permitted adult test")
    args = parser.parse_args()
    configure_logging()
    try:
        asyncio.run(check(load_config(args.config)))
    except Exception as exc:
        print("Connection check blocked or failed:", type(exc).__name__)
        raise SystemExit(1)

