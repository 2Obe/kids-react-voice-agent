# Frieda: hands-free Google Gemini Live voice agent

Python 3.11+ application for Raspberry Pi OS Lite (64-bit), Pi 4/5 and USB audio.
It runs under systemd without a desktop/login. Gemini Live provides cloud
speech-to-speech conversation; Vosk handles local wake and stop detection.
Offline checks need no Google credentials.

## Deployment status

Google's [Gemini API terms](https://ai.google.dev/gemini-api/terms#age-requirements)
exclude clients directed at, or likely to be accessed by, under-18s. Parental
consent and local flags do not override those terms. No suitable separate Google
authorization has been supplied or verified here. See [deployment review](docs/deployment.md).

**Review the example before installation.** The checked-in `control.json` enables
conversations; `config.yaml` selects child mode with verification flags set and
a placeholder authorization reference. These declarations do not establish
authorization, zero retention or GDPR compliance. Installation starts the
service, which can connect when credentials and local gates permit.

For permitted adult technical testing, use `privacy.child_mode_enabled: false`,
review terms/account/data handling, configure the adult gates below, and keep
children from accessing the test. A child deployment requires independently
reviewed authorization covering the endpoint, account, age group and processing.
A different Google service/authentication agreement may require a different implementation.

## How to use on Raspberry Pi

All commands after SSH run **on the Pi**, not in Windows PowerShell.

### 1. Prepare and connect

Install Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. Configure your
username, hostname, SSH and Wi-Fi, or use Ethernet. Connect USB audio and boot:

```bash
ssh YOUR_USER@YOUR_PI_HOSTNAME.local
```

Use the IP address if the hostname does not resolve. Use a reliable power supply;
4 GB RAM or more is recommended. Separate microphone/speaker devices work with
the default half-duplex mode. Natural interruptions require verified hardware
acoustic echo cancellation (AEC), usually in an integrated speakerphone.

### 2. Get the code and install

Push the implementation first, then replace `YOUR_BRANCH` with that branch.
Cloning does not transfer uncommitted changes from your computer.

```bash
sudo apt update
sudo apt install -y git
git clone --branch YOUR_BRANCH https://github.com/2Obe/kids-react-voice-agent.git kids-voice-agent
cd kids-voice-agent
sudo bash scripts/install.sh
sudo systemctl status kids-voice-agent --no-pager
```

Alternatively copy the repository and run the installer from its directory.
The installer installs ALSA/PortAudio and Python dependencies, creates the
`kids-voice-agent` account with audio access, downloads the German Vosk model,
validates configuration/model vocabulary, and enables startup at boot.
It does not configure SSH/Wi-Fi or request an API key.

### 3. Check microphone and speaker locally

Stop the service to free its devices, then test as the service account:

```bash
sudo systemctl stop kids-voice-agent
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/test_audio.py --config /etc/kids-voice-agent/config.yaml
```

Speak during the five-second level check and listen for the tone. No Google
request or recording is made. Edit the **installed** configuration:

```bash
sudoedit /etc/kids-voice-agent/config.yaml
```

The example selects `audio.input_device: default` and
`audio.output_device: "USB PnP Audio Device"`. Prefer the microphone's displayed
name if `default` changes after reboot; this setup used `"USB PnP Sound Device"`.
Use names/indices from the Python device list: those indices are not ALSA card
numbers from `arecord --list-devices` or `aplay --list-devices`.

Keep mono PCM16 at **16,000 Hz input and 24,000 Hz output**. On Linux the
application, audio check and service enable `PA_ALSA_PLUGHW=1` for hardware rate
and channel conversion. No manual service override is required by this version.
Testing successfully under your personal login alone does not establish service-account access.

### 4. Configure credentials and permitted adult testing

Create a dedicated billed Google project and API key using Google's
[authentication instructions](https://ai.google.dev/gemini-api/docs/api-key).
API billing is separate from consumer subscriptions. Limit the key to the
required API where supported, then edit privately:

```bash
sudoedit /etc/kids-voice-agent/.env
```

Enter `GEMINI_API_KEY=YOUR_ACTUAL_KEY`, without parentheses or spaces around
`=`; quotes are optional. The installer sets mode 600 and service-account
ownership. Do not put keys in shell history or the obsolete `server/.env`.

Edit these existing privacy values without removing other required fields:

| Setting | Adult technical testing value |
| --- | --- |
| `privacy.child_mode_enabled` | `false` |
| `privacy.adult_testing_enabled` | `true`, after reviewing terms |
| `privacy.adult_terms_verified` | `true`, after verification |
| `privacy.paid_service_verified` | `true`, after verification |
| `privacy.data_retention_verified` | `true`, after verification |

Without working AEC, keep `conversation.allow_interruptions: false`; do not
claim `audio.hardware_aec_verified: true` without testing. This half-duplex mode
discards microphone samples during playback and its short echo tail, so
interruptions and local spoken stop during playback are unavailable.
Full duplex requires tested hardware AEC and matching audio declarations;
Python does not add software AEC. Child-mode gates also require verified AEC.

Review the example's **USD 2/day, USD 5/month and 60 minutes/day** limits.
These are application limits, not provider billing caps or cost predictions.

### 5. Validate, enable and start

```bash
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/main.py --config /etc/kids-voice-agent/config.yaml --check-config
sudo /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/admin.py --config /etc/kids-voice-agent/config.yaml enable
sudo systemctl start kids-voice-agent
sudo journalctl -u kids-voice-agent -b -n 50 --no-pager
```

Validation checks configuration, prompt, pricing and an enabled farewell WAV;
it does not certify deployment authorization or test the API connection.
`enable` updates local controls while leaving other gates in effect.

With permitted adult testing configured and the service stopped, this optional
**billable** check requests a greeting and verifies returned audio without
opening the microphone or playing that response:

```bash
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/test_connection.py --config /etc/kids-voice-agent/config.yaml --adult-live-test
```

### 6. Talk and verify reboot startup

Once local gates pass, a startup chime plays and default `automatic` mode
connects without a wake phrase. The assistant greets once per service start.
**After the greeting and every completed reply, the same ready chime plays
after the speech. Speak when the chime finishes.** Listening resumes after
speech, cue and echo tail drain; gaps between streamed chunks do not count
as a finished reply.

After **30 minutes without recognized user activity**, it disconnects and
waits locally for **"Hey Frieda"**. Reactivation opens a listening connection
with a ready cue and no repeated greeting. "Stopp", "Tschüss Frieda" or
"Beende das Gespräch" end a conversation earlier; wake reactivation is available
after the three-second cooldown. Administrative, usage and budget limits can
also end/block a conversation. A service restart resets the greeting.

```bash
sudo reboot
```

Verify startup, automatic greeting and the ready cue without logging in.
After inactivity, ordinary speech should not reconnect it; the wake phrase should.
The optional `activation.mode: wake_word` also waits for a wake phrase at startup.

## Update an existing Raspberry Pi installation

Commit and push from your computer. Stop any foreground assistant with Ctrl+C,
then run on the Pi from the original checkout on the same branch:

```bash
cd ~/kids-voice-agent
git pull --ff-only
sudo bash scripts/install.sh
```

Pulling alone does not update `/opt/kids-voice-agent`. The installer copies code
and the service definition, updates dependencies, and restarts the service,
interrupting conversations. It preserves credentials, prompt, pricing, controls,
usage records and installed configuration, apart from updating the usage path
to `/var/lib/kids-voice-agent/usage.json` and applying the startup defaults below;
existing models are reused.

Every install/update sets `activation.mode: automatic`,
`conversation.automatic_greeting: true` and `logging.level: INFO`, including in
an existing installed configuration. Missing keys also use these defaults in
the configuration loader. Other settings remain unchanged.

If upgrading older short-timeout settings, use
`sudoedit /etc/kids-voice-agent/config.yaml` to edit these **existing keys**:

| Setting | Value |
| --- | --- |
| `activation.wake_word` | `Hey Frieda` |
| `conversation.max_session_minutes` | `60` |
| `conversation.inactivity_timeout_seconds` | `1800` |
| `budget.usage_report_timeout_seconds` | `1800` |

Keep other settings, including working device names and echo-control choices.
The longer limits prevent older 20-minute/60-second defaults from ending
listening before 30 minutes idle. Remove obsolete `budget.stop_on_unknown_usage`
if present. An existing `PA_ALSA_PLUGHW=1` service override may remain.
The per-reply ready cue needs no new configuration option.

```bash
sudo systemctl restart kids-voice-agent
sudo systemctl status kids-voice-agent --no-pager -l
sudo journalctl -u kids-voice-agent -b -n 50 --no-pager -o cat
```

## Operation and configuration

### Listening, wake recognition and reconnection

Automatic mode reconnects after provider connection limits/network errors with
bounded backoff while the inactivity window remains open. Fresh connections keep
the last user activity time and do not repeat the greeting; they play a ready
cue when listening resumes. Brief gaps are possible, and prior conversation
context is not carried into the new connection. Sliding context compression is
enabled; session resumption is absent. See
[Google session management](https://ai.google.dev/gemini-api/docs/live-session).

Recognized user activity and server interruption events refresh the idle timer;
silence, assistant speech and cues do not. Defaults are 30 minutes idle, a
60-minute per-connection session limit and 60 minutes daily. Explicit stops,
audio failures, missing usage reports and administrative/usage limits return
to wake standby instead of automatically reopening.
In optional `wake_word` mode, connection failures also require the wake phrase.

Standby makes no Gemini requests and uploads no microphone data; capture
continues locally in bounded RAM. Vosk detects wake activation only in standby
and stop requests while active. Wake activation is inactive during conversation,
farewell and cooldown. An interrupted reply clears queued speech and its cue;
a cancelled turn does not get a completion cue.
Optional farewell playback is off by default and requires a supplied mono PCM16
WAV at 24 kHz, at most five seconds long. SIGTERM closes capture and API use.

The German model uses full-vocabulary recognition and an **exact normalized
utterance match** for `Hey Frieda`. Extra words or the spelling `Frida` can
prevent detection. `wake_word_sensitivity` ranges from 0 to 1 with threshold
`1 - sensitivity`; the current example is 1.0. Higher values increase false
activations without changing matching. Stop detection has a separate threshold.
Test actual voices, distances and noise; vocabulary presence is not acoustic reliability.
Full-vocabulary recognition uses more CPU than a dedicated wake model and can
miss distant speech or unfamiliar voices/pronunciations.

Configured wake words must exist in the model; unknown words fail startup.
`Frieds` is absent from the bundled model. New pronunciations require model
adaptation, not just YAML. Downloads happen during installation only; no
pretrained German openWakeWord model is assumed.

### Changes, controls and shutdown

```bash
sudoedit /etc/kids-voice-agent/system_prompt.md
sudoedit /etc/kids-voice-agent/config.yaml
sudo systemctl restart kids-voice-agent
```

Configuration is reread between activations and while active. YAML changes end
the current session. Prompt/voice changes apply to the next session. Audio,
activation/model, LED, ledger/control paths, pricing path, timezone and pricing
contents require a restart. Relative paths resolve against the configuration
file. Unknown keys, unsupported models/voices, invalid formats, nonfinite limits
and content logging/storage are rejected.

The configured model is `gemini-2.5-flash-native-audio-preview-12-2025`, voice
`Kore`, using the official `google-genai` SDK, Developer API `v1beta` and TLS
WebSocket. German is instructed through the prompt. Changing models requires
reviewing capabilities/pricing/SDK schema and updating the code allowlist and
tests. Verify availability and terms for your account.

Replace `ACTION` below with `enable`, `disable`, `mute` or `unmute`:

```bash
sudo /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/admin.py --config /etc/kids-voice-agent/config.yaml ACTION
```

Controls are checked before audio sends and by the 250 ms supervisor;
missing/malformed controls fail closed. Disabling ends live interaction while
capture remains open. Software mute also leaves capture open; stop the service
or use a hardware mute switch to close capture. The internal `end_conversation`
tool can only end a conversation; it cannot execute code, browse, purchase or
control external devices.

| Action | Command |
| --- | --- |
| Stop capture/API use | `sudo systemctl stop kids-voice-agent` |
| Start again | `sudo systemctl start kids-voice-agent` |
| Disable boot startup | `sudo systemctl disable --now kids-voice-agent` |
| Restore boot startup | `sudo systemctl enable --now kids-voice-agent` |
| Shut down cleanly | `sudo shutdown -h now` |

Stopping alone does not disable boot startup. `sudo bash scripts/uninstall.sh`
removes the base service but retains code, configuration, credentials, models,
the service account and usage records. Existing systemd drop-ins remain.

### Audio tuning and diagnosis

`audio.latency_seconds` defaults to 0.1 (allowed 0.02–1); larger values can reduce
`audio_buffer_warning` gaps. Playback uses host-selected blocks. The bounded
buffer defaults to 60 seconds, about 2.9 MB of PCM (allowed 5–300 seconds), not a
60-second startup delay. Exceeding it ends the session with
`error_code=playback_buffer_limit`. Stopped streams, stalled capture and
unexpected callback failures also end sessions.

For a service-only problem, stop it and run directly as the same account:

```bash
sudo systemctl stop kids-voice-agent
sudo -u kids-voice-agent env PA_ALSA_PLUGHW=1 /opt/kids-voice-agent/.venv/bin/python -u /opt/kids-voice-agent/main.py --config /etc/kids-voice-agent/config.yaml
```

Press Ctrl+C afterward and start the service again. Logs contain fixed
states/reasons, exception class names, numeric provider codes and optional costs,
not conversation text, raw SDK errors, audio or credentials. `gate=` identifies
blocked activation; `session_error`/`session_end` include error code and task
stage. `configuration_invalid` can include a restart-required change: check
configuration as the service account and restart after device changes.
Keep third-party HTTP/SDK debug logging off.

## Installed files and optional GPIO

| Location | Purpose |
| --- | --- |
| `/opt/kids-voice-agent` | Installed code and virtual environment |
| `/etc/kids-voice-agent/config.yaml` | Administrator-owned configuration |
| `/etc/kids-voice-agent/.env` | Mode-600 credentials, service-account owner |
| `/etc/kids-voice-agent/system_prompt.md` | Conversation instructions |
| `/etc/kids-voice-agent/pricing.yaml` | Dated accounting estimates |
| `/etc/kids-voice-agent/control.json` | Atomic enable/mute controls |
| `/etc/kids-voice-agent/models` | Offline German model |
| `/var/lib/kids-voice-agent/usage.json` | Aggregate usage/incomplete-estimate flag |

For the optional LED, install `requirements-led.txt` into the installed virtual
environment, add the service account to `gpio`, add
`SupplementaryGroups=audio gpio` through `systemctl edit`, and configure
`status_led` with suitable resistor/wiring. It indicates open capture, including
standby. Pi 5 uses lgpio. This path needs hardware verification.

## Local development and offline verification

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python main.py --check-config
python -m unittest discover -s tests -v
```

Extract [vosk-model-small-de-0.15](https://alphacephei.com/vosk/models) into
`models/` for local recognition. `--check-config` opens no audio/network and
does not load the wake model; application startup also validates its vocabulary.
For permitted local live testing, copy `.env.example` to `.env`, restrict it
to mode 600 on Linux, and configure the same gates as above. Local checks are
`python scripts/test_audio.py` and the billable
`python scripts/test_connection.py --adult-live-test`.

The former browser application is unused. Preserved `server/.env` and
`server/user_data` are unrelated; only `.env` beside the selected configuration
or its configured environment variable supplies credentials.

## Usage and financial controls

`pricing.yaml` records estimates effective/verified on 2026-11-30: USD per
million tokens of 0.50 input text, 3.00 input audio, 2.00 output text including
thinking and 12.00 output audio. Recheck
[Google pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-2.5-flash-native-audio)
before deployment/model changes. Application limits default to USD 2/day and
USD 5/month; silence during an open session can also incur costs.

Reports accumulate modalities, cached subsets, thoughts and tool prompts.
Full reported context is charged each time. Cached tokens are not counted twice
or given an undocumented discount; thoughts are conservatively charged
separately, and tool prompts use the highest input rate. Missing modalities use
the highest applicable rate; counters without direction use the highest overall
rate. Repeated/cumulative reports can overcount. Empty reports do not reset the
watchdog; contradictory counters/unsupported modalities end the session with a
fixed rejection reason.

Each session adds a visible USD 0.10 `reserved_usd` allowance, included in totals,
for delayed/final usage; the same headroom must remain before use. The current
missing-report timeout is 1,800 seconds. Recorded estimates are not invoices or
guaranteed provider spending caps: metadata delays, omitted usage, in-flight
work, context, price changes, taxes and other clients can exceed them. Use a
dedicated project and provider quotas/alerts; budget alerts are not hard caps.

The ledger uses a process lock, unique sibling temporary files, atomic replace,
fsync, Europe/Berlin daily buckets and an in-flight marker. Duration writes are
batched to at most once per second; session boundaries/nonempty reports request
immediate saves. Temporary failures log `usage_checkpoint_deferred` with fixed
operation/error codes. In-memory accounting continues, later iterations retry,
and `usage_checkpoint_recovered` confirms recovery. Shutdown tries once more;
unsaved changes may be lost on exit. Administrative control writes report
failures rather than claiming success. Time crossing midnight is split by day.

Interrupted sessions, missing reports, unpriced usage or unfinished in-flight
accounting mark `unknown_usage`. This is informational: it does not block future
activation or erase charges, reserves or duration. Do not delete the ledger
to recover from a failure.

For optional correction after checking provider billing, stop the daemon and use
the installed `admin.py` command with `usage` or
`reconcile --additional-usd VERIFIED_AMOUNT --billing-verified` instead of
`ACTION` above. Supply a real nonnegative numeric missing cost; it is added to
today's estimates and marks them reconciled. The same lock prevents ledger
administration while the daemon runs.

## Verification

Automated tests use fake audio and mocked API messages, not billable Google
calls. See [hardware acceptance](docs/hardware_acceptance.md) for the 30 Pi checks
and [implementation report](docs/implementation_report.md) for implementation
evidence. Boot, systemd deployment, acoustics, GPIO and account-specific live
behavior need verification on the actual Pi; the Windows workspace cannot certify them.
