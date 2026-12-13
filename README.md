# Frieda: hands-free Google Gemini Live voice agent

A new native Python application for Raspberry Pi OS Lite (64-bit), Pi 4/5,
Python 3.11+, and a USB microphone/speaker. It runs under systemd without a
desktop or login. Google Gemini Live is the sole cloud AI interface. Live
interaction is **disabled by default**; offline tests need no credentials.

## Deployment status

**Child-facing deployment is blocked under the standard Gemini Developer API
terms.** Google's [age requirements](https://ai.google.dev/gemini-api/terms#age-requirements)
exclude clients directed at, or likely to be accessed by, under-18s. Parental
consent does not override this restriction. No suitable authorization or
customer agreement has been supplied or verified for this repository.

Keep `privacy.child_mode_enabled: false`. A child deployment requires a separately
reviewed Google authorization covering this specific use, API endpoint, account,
age group and data processing. If the agreement requires another Google service
or authentication method, this Developer API implementation does not satisfy it.
See [deployment review](docs/deployment.md). Configuration flags are administrator
declarations; they do not prove authorization, zero retention or GDPR compliance.

Adults can run expressly permitted technical tests after reviewing the service
terms, enabling the adult gates, and ensuring children cannot access the device.
The software never switches providers or enables live access automatically.

## How to use on Raspberry Pi

Follow these steps on a Raspberry Pi 4 or 5. Initial setup is administered over
SSH; everyday voice operation needs only power, network and the USB audio device.
Live steps below are for permitted **adult-only technical testing**. Keep child
interaction disabled until the [deployment prerequisites](docs/deployment.md)
have been independently satisfied.

### 1. Prepare the Raspberry Pi

Use Raspberry Pi Imager to install **Raspberry Pi OS Lite (64-bit)** on the SD
card. Configure your own username/password, hostname, SSH access and Wi-Fi, or
connect Ethernet. Attach a USB conference speakerphone, insert the card and power
on the Pi. Connect from your computer, replacing the example login and hostname:

```bash
ssh YOUR_USER@YOUR_PI_HOSTNAME.local
```

Use the Pi's IP address if the `.local` hostname does not resolve. All subsequent
commands run in this SSH session on the Pi, not in Windows PowerShell.

### 2. Put this version of the repository on the Pi

Copy the repository version containing this implementation to the Pi, or clone
it after that version has been published to Git. For a published branch:

```bash
sudo apt update
sudo apt install -y git
git clone --branch YOUR_BRANCH https://github.com/2Obe/kids-react-voice-agent.git kids-voice-agent
cd kids-voice-agent
test -f scripts/install.sh
```

Replace `YOUR_BRANCH` with the branch containing the new implementation. Cloning
does not transfer uncommitted changes from your computer. If you copied the
repository instead, change into its directory and check that `scripts/install.sh`
exists before proceeding.

### 3. Install and register automatic startup

```bash
sudo bash scripts/install.sh
sudo systemctl status kids-voice-agent --no-pager
```

The installer creates the Python environment, downloads the offline German model
and enables startup at boot. Its initial standby is local; live interaction stays
disabled. Installed configuration lives in `/etc/kids-voice-agent`, so edit those
files for the service rather than the copies in your checkout.

### 4. Check the microphone and speaker locally

Stop the service to free its audio devices, then run the local check as the same
account that normally runs the assistant:

```bash
sudo systemctl stop kids-voice-agent
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/test_audio.py --config /etc/kids-voice-agent/config.yaml
```

Speak during the five-second level check and listen for the test tone. This check
does not contact Google or save audio. If the wrong device is selected, use the
printed device list to set `audio.input_device` and `audio.output_device` in:

```bash
sudoedit /etc/kids-voice-agent/config.yaml
```

The tested setup uses `input_device: default` for the USB microphone and
`output_device: "USB PnP Audio Device"` for the separate USB speaker. For other
hardware, use its name from the printed device list, or `default` if it selects
the correct device. The device indices printed by Python are not ALSA card
numbers from `arecord --list-devices` or `aplay --list-devices`.

On Linux, the application and this check enable ALSA's `plughw` conversion through
`PA_ALSA_PLUGHW=1` before initializing PortAudio. This handles USB devices whose
native rates differ from the required 16 kHz input and 24 kHz output. Leave
`input_sample_rate: 16000` and `output_sample_rate: 24000` unchanged. The systemd
service includes the same environment setting; no manual override is needed.
The service account needs working audio permissions; a successful test under
your personal login alone does not establish that.

### 5. Configure the Google key and adult testing prerequisites

Create a billed Google project and Gemini API key as described under
[adult-only live technical testing](#adult-only-live-technical-testing). Edit the
installed credential file privately:

```bash
sudoedit /etc/kids-voice-agent/.env
```

Set `GEMINI_API_KEY` there. The installer already restricts this file's permissions.
Do not use the obsolete `server/.env` or paste the key into a shell command.

In `/etc/kids-voice-agent/config.yaml`, keep `privacy.child_mode_enabled: false`.
Only after reviewing the applicable terms and account/data handling, set
`adult_testing_enabled`, `adult_terms_verified`, `paid_service_verified` and
`data_retention_verified` in the `privacy` section to `true`. Edit existing values
without replacing the complete section or removing its other required fields.

For natural interruptions, verify the speakerphone's actual hardware AEC and set
`audio.hardware_aec_verified: true`. If AEC is unavailable, leave that declaration
false and set `conversation.allow_interruptions: false` for adult half-duplex
testing; you cannot interrupt speech in that mode. Review `budget.daily_limit`
and `budget.monthly_limit`, initially USD 2 and USD 30, before enabling API use.

### 6. Validate configuration and enable the assistant

```bash
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/main.py --config /etc/kids-voice-agent/config.yaml --check-config
sudo /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/admin.py --config /etc/kids-voice-agent/config.yaml enable
```

Configuration validation does not certify provider authorization or privacy.
The enable command leaves all other gates in effect. With the service still
stopped, you can optionally perform this billable adult connection check; it
sends a greeting request without using the microphone:

```bash
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/test_connection.py --config /etc/kids-voice-agent/config.yaml --adult-live-test
```

### 7. Start the service and talk

```bash
sudo systemctl start kids-voice-agent
sudo journalctl -u kids-voice-agent -n 50 --no-pager
```

After startup, the ready chime plays and the assistant connects automatically.
It greets you once per service start, then listens without a wake phrase. The
default half-duplex setting ignores the microphone during playback to prevent
self-interruption; wait until the response ends before speaking.

After **30 minutes without recognized user activity**, it disconnects and waits
locally. Say **"Hey Frieda"** to reactivate it using the existing wake detector
and activation chime. It then listens without repeating the greeting. Say
**"Stopp"**, **"Tschüss Frieda"** or **"Beende das Gespräch"** to end a conversation
earlier; reactivation after the three-second cooldown also uses the wake phrase.
Existing administrative, budget and usage limits remain in effect.

If activation is blocked, inspect the journal's `gate=` reason and the relevant
configuration. Incomplete usage estimates do not prevent another activation;
recorded spending and time limits still apply.

### 8. Verify hands-free startup after reboot

```bash
sudo reboot
```

After the Pi boots, the service should play the ready chime, connect and greet
once without a login or wake phrase. Talk normally afterward. After 30 minutes
of user inactivity, verify that ordinary speech does not reconnect it and that
"Hey Frieda" reactivates listening without another greeting. Inspect service
status over SSH if it does not become available. The optional `wake_word` mode
retains the older behavior of waiting for a wake phrase at startup.

### 9. Change the personality, voice or limits

```bash
sudoedit /etc/kids-voice-agent/system_prompt.md
sudoedit /etc/kids-voice-agent/config.yaml
sudo systemctl restart kids-voice-agent
```

Edit the prompt for speaking style, `google.voice` for a supported native voice,
and the conversation/budget sections for limits. Prompt and voice changes apply
to new sessions; restarting also applies device and wake-model changes. A
restart ends any active conversation. See the configuration details below for
settings that specifically require a restart.

### 10. Pause, resume or shut down

Disable conversations while keeping the service in local standby:

```bash
sudo /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/admin.py --config /etc/kids-voice-agent/config.yaml disable
```

Run the same command with `enable` to allow activation again. To close microphone
capture completely, use `sudo systemctl stop kids-voice-agent`; resume with
`sudo systemctl start kids-voice-agent`. Stopping alone does not disable boot
startup. Use `sudo systemctl disable --now kids-voice-agent` to prevent it, and
`sudo systemctl enable --now kids-voice-agent` to restore it.

Before removing power, shut the Pi down cleanly:

```bash
sudo shutdown -h now
```

## Installation on Raspberry Pi

Use Raspberry Pi OS Lite 64-bit, a reliable power supply, network access, and a
USB conference speakerphone with hardware acoustic echo cancellation (AEC).
4 GB RAM or more is recommended. GPIO is used only for the optional status LED.

From the checked-out repository:

```bash
sudo bash scripts/install.sh
sudo systemctl status kids-voice-agent
sudo journalctl -u kids-voice-agent -f
```

The installer installs PortAudio/ALSA and Python dependencies, creates an
unprivileged `kids-voice-agent` account in the audio group, downloads the official
German Vosk model during installation, validates configuration/model vocabulary,
and enables the service at boot. It does not configure Wi-Fi or SSH; set those
up through Raspberry Pi OS administration. It never prompts for or prints a key.

| Location | Purpose |
| --- | --- |
| `/opt/kids-voice-agent` | Read-only application and virtual environment |
| `/etc/kids-voice-agent/config.yaml` | Administrator-owned configuration |
| `/etc/kids-voice-agent/.env` | Credentials, mode 600, service-account owner |
| `/etc/kids-voice-agent/system_prompt.md` | Editable instructions |
| `/etc/kids-voice-agent/pricing.yaml` | Dated Google pricing |
| `/etc/kids-voice-agent/control.json` | Atomic administrator enable/mute controls |
| `/etc/kids-voice-agent/models` | Offline German model |
| `/var/lib/kids-voice-agent/usage.json` | Durable usage aggregates and unknown-usage flag |

Reinstallation preserves credentials, prompt, pricing and controls, and keeps
configuration apart from updating the usage path to the service state directory.
Review changes to the example configuration manually after upgrading. Audio
streams use mono PCM16 at 16 kHz input and 24 kHz output. Linux hardware devices
use ALSA's `plughw` layer for sample-rate and channel conversion by default.

Uninstall the registered service with `sudo bash scripts/uninstall.sh`.
It retains credentials, code, the service account, models and financial records;
it does not purge user data or alter repository history.

## Update an existing Raspberry Pi installation

Commit and push the changes from your computer to the branch used on the Pi.
Then, in the Pi's SSH session, change to the original Git checkout (adjust the
path if necessary) and pull that branch:

```bash
cd ~/kids-voice-agent
git pull --ff-only
sudo bash scripts/install.sh
```

Pulling alone does not update the installed application in `/opt/kids-voice-agent`.
Rerunning the installer copies the updated code and service definition, updates
dependencies, and restarts the service. It preserves installed credentials,
configuration, prompt, pricing, controls and usage records, and reuses the
existing wake model. Updates interrupt any active conversation.

For this USB audio update, the speaker default in the checkout is
`audio.output_device: "USB PnP Audio Device"`. If you already set this in
`/etc/kids-voice-agent/config.yaml`, keep it. Otherwise change that existing
setting using `sudoedit /etc/kids-voice-agent/config.yaml`. Existing installations
keep their device settings rather than adopting the checkout's defaults.
The service's new conversion setting is installed automatically. A previous
systemd override setting `PA_ALSA_PLUGHW=1` can remain in place.

For automatic listening with the 30-minute inactivity timeout, edit the existing
values in `/etc/kids-voice-agent/config.yaml` after upgrading; the installer
preserves this file. Keep all other keys, device settings and credentials:

```yaml
activation:
  mode: automatic
  wake_word: Hey Frieda
conversation:
  automatic_greeting: true
  max_session_minutes: 60
  inactivity_timeout_seconds: 1800
budget:
  usage_report_timeout_seconds: 1800
```

These are selected keys to edit, not replacement sections. Restart the service
after saving. The longer session limit and usage-report timeout prevent the old
20-minute/60-second defaults from ending listening before 30 minutes of silence.
Keep `conversation.allow_interruptions: false` for separate microphone/speaker
hardware without working echo cancellation. "Hey Frieda" is the supported
reactivation phrase; "Frieds" is absent from the bundled German model.

Verify local audio with the updated script, then restart the service:

```bash
sudo systemctl stop kids-voice-agent
sudo -u kids-voice-agent /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/test_audio.py --config /etc/kids-voice-agent/config.yaml
sudo systemctl start kids-voice-agent
sudo systemctl status kids-voice-agent --no-pager
sudo journalctl -u kids-voice-agent -n 50 --no-pager
```

## Local development and offline verification

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python main.py --check-config
python -m unittest discover -s tests -v
```

For local wake detection, download and extract
[vosk-model-small-de-0.15](https://alphacephei.com/vosk/models) into `models/`.
`main.py --check-config` checks YAML, prompt, pricing and an enabled farewell
file without opening devices or network connections. Starting `main.py` also
validates the offline model and its wake vocabulary. Paths resolve against the
configuration file, regardless of the current working directory.

The old browser application and prompt have been removed. Any existing
`server/.env` and `server/user_data` are preserved as unrelated local data and
are neither read nor used. The new application reads only `.env` next to its
configuration file, or the configured environment variable.

## Adult-only live technical testing

Create a dedicated billed Google project with Gemini API access and an API key
using Google's [authentication instructions](https://ai.google.dev/gemini-api/docs/api-key).
Limit the key to its required API where supported. API billing is independent
of consumer Google subscriptions. The implementation uses the official
`google-genai` SDK, Developer API `v1beta`, and a TLS WebSocket.

```bash
cp .env.example .env
chmod 600 .env
# Edit .env privately; do not put the key in command history.
```

On the installed Pi use `sudoedit /etc/kids-voice-agent/.env` instead. Review the
current terms, paid account, data processing and retention, then explicitly set:

```yaml
privacy:
  # Keep all other required privacy keys in config.yaml.
  child_mode_enabled: false
  adult_testing_enabled: true
  adult_terms_verified: true
  paid_service_verified: true
  data_retention_verified: true
```

With `allow_interruptions: true`, verify the speakerphone's actual AEC and set
`audio.hardware_aec_verified: true`. This setting records a hardware test; Python
does not add software AEC. If unavailable, set `allow_interruptions: false` for
adult half-duplex testing. In that mode microphone samples during playback and
its short echo tail are discarded, so speech interruption and local stop during
playback are unavailable. Child deployment requires verified hardware AEC.

Enable locally with `python scripts/admin.py enable`, or on the installed Pi:

```bash
sudo /opt/kids-voice-agent/.venv/bin/python /opt/kids-voice-agent/scripts/admin.py --config /etc/kids-voice-agent/config.yaml enable
```

Enabling does not bypass other gates. Run `python main.py` locally, or use the
installed service. The default `activation.mode: automatic` connects after the
startup chime and greets once, then listens until 30 minutes of user inactivity.
Say “Hey Frieda” to reactivate after inactivity or an explicit stop; later
activations listen without another greeting. `activation.mode: wake_word` waits
for the wake phrase even at startup.

```bash
python scripts/test_audio.py --config config.yaml
python scripts/test_connection.py --config config.yaml --adult-live-test
```

Stop the service before standalone checks on the Pi. The audio tool lists devices,
displays microphone levels, and plays a local tone; it saves no audio. The live
tool is gated and billable, sends a text greeting without microphone access,
checks a native audio response, and records usage. It is not part of automated
tests and was not executed during this implementation.

## Conversation behavior

```mermaid
stateDiagram-v2
    [*] --> STARTING
    STARTING --> STANDBY
    STANDBY --> CONNECTING: local wake / initial automatic activation
    CONNECTING --> GREETING: prerequisites verified
    GREETING --> LISTENING
    LISTENING --> PROCESSING: user speech
    PROCESSING --> SPEAKING: native audio
    SPEAKING --> LISTENING: finished / interruption
    CONNECTING --> DISCONNECTING: failure / administrative stop
    LISTENING --> DISCONNECTING: spoken stop / timeout / limit
    PROCESSING --> DISCONNECTING: spoken stop / timeout / limit
    SPEAKING --> DISCONNECTING: spoken stop / timeout / limit
    DISCONNECTING --> STANDBY: close, persist, discard audio, cooldown
```

Standby makes no Google API requests, maintains no API session and sends no
microphone data. Capture is bounded in RAM. On activation all standby and
handshake audio is discarded. The wake detector never runs in wake mode during
a conversation or farewell/cooldown, preventing the assistant from waking itself.

Gemini performs native speech-to-speech turn-taking and server VAD. Interruptions
clear queued playback. “Stopp”, “Tschüss Frieda”, “Frieda, hör bitte auf”,
“Ich möchte nicht mehr reden”, “Beende das Gespräch” and “Bis später” terminate
through offline German recognition, ephemeral input transcription matching, or
the sole internal `end_conversation` function. Equivalent natural requests rely
on the model's function call. No tool can run code, access the web or control
external devices. Stop requests are never answered with encouragement to continue.

Termination disables transmission, clears playback, closes the WebSocket (also
canceling generation), persists usage, and returns to standby after cooldown.
Optional farewell playback requires a supplied local WAV and is disabled by
default. SIGTERM cancels connecting tasks and releases audio. A few submitted
samples can remain in the physical device buffer.

Only recognized **user** activity updates inactivity timing. Continuous microphone
silence and the assistant's own responses do not keep a conversation alive.
Defaults are 30 minutes inactivity, 60 minutes maximum session, 60 minutes daily.
In automatic mode, provider connection limits and network errors reconnect with
the existing backoff while the inactivity window remains open. These fresh
connections keep the last user activity time and do not replay the greeting or
startup chime. There can be brief connection gaps, and conversation context is
not carried into the new connection. Sliding context compression is enabled;
session resumption is absent. Explicit stops, inactivity, audio failures and
usage/administrative limits still return to wake standby. In `wake_word` mode,
connection failures also require the wake phrase. See
[session management](https://ai.google.dev/gemini-api/docs/live-session).

## Wake phrase and echo control

The chosen alternative to openWakeWord is Vosk's lightweight German speech
recognizer, with a fully local model path, exact normalized phrase matching,
word-confidence threshold, reset and cooldown. The official small German model
is listed for Raspberry Pi and Linux ARM64 is supported by Vosk. The downloaded
model's vocabulary was checked and contains “hey” and “frieda”. That is a
vocabulary check, not an acoustic reliability result.

The full German vocabulary is retained to avoid forcing unrelated speech into
a tiny wake grammar. `wake_word_sensitivity` ranges from 0 to 1; the minimum
word-confidence threshold is `1 - sensitivity`. Higher sensitivity admits more
false activations. Default 0.8 requires tuning with real positive and negative
audio in the target room. Stop recognition has its own confidence threshold.
Full-vocabulary recognition uses more CPU than a purpose-trained wake model and
may reject children's voices, distant speech or unusual pronunciation.

No pretrained German “Hey Frieda” model is assumed for openWakeWord:
[its documented pretrained language is English](https://github.com/dscripka/openWakeWord#language-support).
Changing wake phrases validates every word against the installed Vosk vocabulary
and fails startup if words are absent. Select another tested German phrase or
adapt/train the German Vosk dictionary/model; YAML cannot add pronunciations.
Model downloads happen only during installation.

## Configuration and administration

All settings are defined in `config.yaml`. Unknown keys, unsupported models or
voices, invalid formats, nonfinite limits and content logging/storage are
rejected. The reviewed model is `gemini-2.5-flash-native-audio-preview-12-2025`;
the default native voice is `Kore`. It remains listed in Google's current model
and pricing documentation. Another model requires reviewing its features,
pricing and SDK schema and updating the explicit model allowlist and tests.
Voice options use the documented prebuilt native voice list. German is instructed
through the prompt; no unsupported native-audio `language_code` is sent.

Configuration is reread between activations and while active. Any YAML change
during a session ends it. Prompt and voice changes apply to the next session.
Devices, activation settings/model, LED, ledger/control paths, pricing path and
timezone require a service restart. Invalid config stops active transmission
and blocks activation. Changes to price contents also require a restart. External
prompt contents are read when opening each session.

Use SSH and `sudoedit` for configuration, and `scripts/admin.py disable`, `mute`,
`unmute`, or `enable` for atomic control updates. Include the installed `--config`
path as in the example above. Control is checked before each audio send and by
a 250 ms supervisor. Missing/malformed controls fail closed. Software mute blocks
local analysis and API transmission; capture remains open for standby. Stop the
service or use a hardware microphone mute switch when capture itself must cease.

`sudo systemctl stop kids-voice-agent` stops capture and API use. Logs contain
fixed state/reason codes, exception class names, and optional aggregate cost;
no conversation text, raw SDK messages, audio or credentials. Protect system
access and do not enable third-party HTTP/SDK debug logging.

The optional LED requires `requirements-led.txt`, safe resistor/LED wiring and
GPIO permissions. It lights whenever the microphone is open, including standby.
On the installed Pi, install those extras into `/opt/kids-voice-agent/.venv`, add
the account to the `gpio` group, add `SupplementaryGroups=audio gpio` through
`systemctl edit`, and configure `status_led.enabled`. Pi 5 uses lgpio. This hardware
path is untested.

Audio defaults to `audio.latency_seconds: 0.1`, with the output callback block
size selected by the host audio driver. If the device logs repeated
`audio_buffer_warning` messages, a larger latency can reduce gaps; the accepted
range is 0.02 to 1 second. PortAudio underflow/overflow and startup priming flags
are counted and reported without permanently disabling capture. Stopped streams,
stalled microphone callbacks and unexpected callback failures still end a session.
Restart the service/application after changing audio settings.

The playback buffer defaults to `audio.max_playback_buffer_seconds: 60` (about
2.9 MB of PCM), because Gemini can generate audio faster than it is played.
Playback starts on the first chunk; this limit does not introduce a 60-second
startup delay. The buffer remains bounded and is cleared on interruptions or
stop. Its configurable range is 5 to 300 seconds. Exceeding it ends the session
with `reason=audio_error` and `error_code=playback_buffer_limit`.

On failures, both the warning and `session_end` include a specific local error
code or numeric Google API/WebSocket code and the task stage. An
`error_code=microphone_stalled` or `output_stream_stopped` identifies a local
audio failure; a numeric code from `gemini_receiver` identifies a provider or
connection error. Exception messages and server payloads remain excluded.

## Usage and financial controls

`pricing.yaml` records the source, applicable date and verification date (2026-11-30). Published
paid prices per million tokens are USD 0.50 input text, 3.00 input audio, 2.00
output text including thinking, and 12.00 output audio. Defaults of **USD 2/day
and USD 30/month are configurable limits**, not operating-cost predictions.
[Google pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-2.5-flash-native-audio)
must be rechecked before a live deployment or changing models.

Each usage report contributes input/output modality counts, cached-token subset,
thoughts and tool-prompt counts. Full input/context is charged per report; cached
tokens are tracked without adding them a second time, with no undocumented
discount. Thoughts are conservatively charged separately at the text output rate,
and tool prompt tokens at the highest input rate. Optional zero counters may be
omitted by the Google SDK. Missing modality details are retained as unclassified
tokens and charged at the highest input or output rate; tokens without a known
direction use the highest overall rate. Empty reports do not reset the reporting
timeout. Contradictory counts, invalid counters or unsupported explicit modalities
end the current session. Rejection logs include a fixed reason code without the raw
report. If a provider release repeats or sends
cumulative reports, totals can overcount; these are conservative estimates and
must be reconciled with Google billing, not represented as an invoice.

An additional USD 0.10 per activated session is retained as a visible
`reserved_usd` allowance for delayed/final usage and included in `usd` totals.
The same headroom must remain before starting/continuing. A reporting timeout
ends sessions with missing metadata. JSON checkpoints use atomic replacement,
fsync, a process lock, daily buckets in Europe/Berlin, and an in-flight marker.
Duration checkpoints are batched to at most one per second; session boundaries
and nonempty usage reports request an immediate checkpoint. Each write uses a
unique temporary file next to the ledger. A temporary file-access error (for
example, a OneDrive sync lock on Windows) logs `usage_checkpoint_deferred` with
fixed operation and numeric OS error codes. Counters remain in memory, budgets
continue to use those counters, and later active/standby iterations retry the
write without a blocking retry loop. `usage_checkpoint_recovered` confirms the
retry succeeded. Shutdown makes one final attempt. If file access remains
unavailable through exit, changes since the last successful checkpoint cannot
be guaranteed to survive restart. Control-file writes still report failures
rather than claiming an administrative change succeeded.
Elapsed time crossing local midnight is split between dates. Restart after an
unfinished session, absent reports, unpriced usage or an active connection error
marks estimates as incomplete in the ledger's `unknown_usage` field. This is
informational: it does not block new conversations or require reconciliation.
Existing ledgers containing that flag work without any manual changes, and all
recorded charges, reserves and duration totals remain intact.

The former `budget.stop_on_unknown_usage` option has been removed. The checkout's
configuration is updated; remove that key from any separately installed config
when upgrading. Restart the application to use the new behavior. Do not delete
usage records to recover from a failed session.

In automatic mode, network failures and provider connection limits retry with
bounded exponential delay until the user inactivity timeout. Reconnection does
not reset that timeout. All deployment and recorded usage limits are checked
again before opening another connection. An inactivity timeout or explicit stop
returns to local standby until the next wake phrase.

Optional accounting adjustment, after stopping the daemon and checking the
provider's final billing records:

```bash
python scripts/admin.py --config config.yaml usage
python scripts/admin.py --config config.yaml reconcile --additional-usd 0.12 --billing-verified
```

Supply the verified missing cost rather than the example amount. This optional
command adds a charge to today's budget and marks estimates reconciled; it is
not needed to resume conversations and does not rewrite historical invoices.
Spending limits use the recorded estimates, which may omit unreported charges.
An application allowance cannot guarantee
a provider billing cap: metadata delays, context charges, in-flight generation,
close latency, taxes, price changes and other clients can exceed it. Use a
dedicated project and provider quotas/alerts as appropriate; budget alerts are
not hard spending caps.

## Verification

See [hardware acceptance](docs/hardware_acceptance.md) for all 30 Pi checks and
[implementation report](docs/implementation_report.md) for completed verification
and remaining work. Automated tests use fake audio and mocked API messages.
Physical Pi boot, systemd deployment, real-time acoustics and authorized live
Google calls have not been verified in this Windows workspace.
