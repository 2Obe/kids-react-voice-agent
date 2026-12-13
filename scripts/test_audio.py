"""Local adult audio check: no Google connection and no stored microphone audio."""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_loader import load_config


async def check(config):
    import numpy as np
    # Configure ALSA conversion before sounddevice initializes PortAudio.
    from audio_manager import AudioManager
    import sounddevice as sd
    print(sd.query_devices())
    audio = AudioManager(config)
    try:
        audio.start()
        print("Microphone open for 5 seconds; displaying levels only.")
        end = asyncio.get_running_loop().time() + 5
        while asyncio.get_running_loop().time() < end:
            data = np.frombuffer(await audio.read(), dtype="<i2").astype(float)
            print(f"RMS: {np.sqrt(np.mean(data ** 2)):.0f}")
        samples = np.arange(6000) / 24000
        audio.enqueue((np.sin(samples * 2 * np.pi * 440) * 2000).astype("<i2").tobytes())
        await asyncio.sleep(0.5)
        print("Local tone played. This does not verify echo cancellation.")
    finally:
        audio.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(Path(__file__).resolve().parents[1] / "config.yaml"))
    args = parser.parse_args()
    asyncio.run(check(load_config(args.config)))

