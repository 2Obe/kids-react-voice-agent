#!/usr/bin/env bash
set -euo pipefail
# Run from a checkout on Raspberry Pi OS Lite 64-bit, Python 3.11+.
if [[ ${EUID} -ne 0 ]]; then echo 'Run with sudo bash scripts/install.sh'; exit 1; fi
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
app_dir=/opt/kids-voice-agent
config_dir=/etc/kids-voice-agent
state_dir=/var/lib/kids-voice-agent
apt-get update
apt-get install -y python3 python3-venv python3-dev libportaudio2 portaudio19-dev alsa-utils ca-certificates unzip curl build-essential
id kids-voice-agent >/dev/null 2>&1 || useradd --system --home-dir "$state_dir" --shell /usr/sbin/nologin kids-voice-agent
usermod -a -G audio kids-voice-agent
install -d -m 755 "$app_dir" "$app_dir/scripts" "$config_dir" "$config_dir/assets" "$config_dir/models"
install -d -m 700 -o kids-voice-agent -g kids-voice-agent "$state_dir"
if [[ -f /etc/systemd/system/kids-voice-agent.service ]]; then systemctl stop kids-voice-agent.service; fi
for file in main.py config_loader.py gemini_live_client.py audio_manager.py wake_word_detector.py session_manager.py safety_manager.py usage_tracker.py requirements.txt requirements-led.txt; do
    install -m 644 "$source_dir/$file" "$app_dir/$file"
done
for file in admin.py test_audio.py test_connection.py; do
    install -m 644 "$source_dir/scripts/$file" "$app_dir/scripts/$file"
done
python3 -m venv "$app_dir/.venv"
"$app_dir/.venv/bin/pip" install -r "$app_dir/requirements.txt"
# Keep previous credentials/configuration on reinstall. No key is requested on
# a command line or sent to shell history; the administrator edits a mode-600 file.
if [[ ! -f "$config_dir/.env" ]]; then install -m 600 "$source_dir/.env.example" "$config_dir/.env"; fi
for file in config.yaml pricing.yaml system_prompt.md control.json; do
    if [[ ! -f "$config_dir/$file" ]]; then install -m 640 "$source_dir/$file" "$config_dir/$file"; fi
done
chown root:kids-voice-agent "$config_dir" "$config_dir"/{config.yaml,pricing.yaml,system_prompt.md,control.json}
chmod 750 "$config_dir"
# SDK reads this file itself; only the service account and root can read it.
chown kids-voice-agent:kids-voice-agent "$config_dir/.env"
chmod 600 "$config_dir/.env"
"$app_dir/.venv/bin/python" - "$config_dir/config.yaml" <<'PY'
import sys, yaml
from pathlib import Path
path = Path(sys.argv[1])
config = yaml.safe_load(path.read_text())
config['administration']['usage_path'] = '/var/lib/kids-voice-agent/usage.json'
path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
PY
# Download the official offline German model during installation, never at boot.
model_dir="$config_dir/models/vosk-model-small-de-0.15"
if [[ ! -d "$model_dir" ]]; then
    archive=$(mktemp)
    trap 'rm -f -- "$archive"' EXIT
    curl --fail --location --proto '=https' --tlsv1.2 'https://alphacephei.com/vosk/models/vosk-model-small-de-0.15.zip' -o "$archive"
    unzip -q "$archive" -d "$config_dir/models"
fi
chmod -R a+rX "$config_dir/models"
install -m 644 "$source_dir/services/kids-voice-agent.service" /etc/systemd/system/kids-voice-agent.service
runuser -u kids-voice-agent -- "$app_dir/.venv/bin/python" "$app_dir/main.py" --config "$config_dir/config.yaml" --check-config
runuser -u kids-voice-agent -- "$app_dir/.venv/bin/python" - "$config_dir/config.yaml" "$app_dir" <<'PY'
import sys
sys.path.insert(0, sys.argv[2])
from config_loader import load_config
from wake_word_detector import WakeWordDetector
WakeWordDetector(load_config(sys.argv[1]))
print('Offline model and wake vocabulary validated; acoustic acceptance still required.')
PY
systemctl daemon-reload
systemctl enable --now kids-voice-agent.service
sleep 2
systemctl is-active --quiet kids-voice-agent.service
echo 'Installed. Live access remains disabled. Review /etc/kids-voice-agent/config.yaml and the deployment gate in README.md.'
echo 'Set credentials using sudoedit /etc/kids-voice-agent/.env. Inspect: journalctl -u kids-voice-agent.service'

