# Clean-slate implementation report

Implemented on branch `feature_google_hands_free`, 2026-11-30. This is a new
application with a root-level entry point and independent components. No legacy
application source or behavior was reused.

## New implementation

| Component | Responsibility |
| --- | --- |
| `main.py` | Headless startup, instance lock, signals, content-free logging |
| `config_loader.py`, `config.yaml` | Complete strict configuration and path validation |
| `gemini_live_client.py` | Official SDK, authenticated TLS Live session, PCM transmission, turn iterator |
| `audio_manager.py` | One microphone/speaker pair, bounded RAM buffers, volume and immediate queue clear |
| `wake_word_detector.py` | Offline German wake phrase and independent local stop recognition |
| `session_manager.py` | Explicit states, greeting, streaming, interruption, stop, timeout and cleanup |
| `safety_manager.py` | Provider, privacy, adult/child, parental, AEC and administrative gates |
| `usage_tracker.py`, `pricing.yaml` | Google-specific cost estimates, reserves, crash-safe aggregates and limits |
| `system_prompt.md` | New editable German learning/storytelling and safety instructions |
| `scripts/`, `services/` | Installation/uninstallation, systemd, SSH admin, audio and gated connection checks |
| `tests/` | New offline unit and integration suite |

The state machine returns to local standby after a completed or failed session.
Standby constructs no cloud client or session and never transmits captured audio.
Wake audio and audio buffered during handshake/cooldown are discarded. Optional
automatic mode attempts one initial conversation; later activation is by voice.

Stop has application-level priority. Offline recognition, ephemeral transcription
matching and the sole internal `end_conversation` declaration can stop the session.
No arbitrary tool dispatch, web access or device actions are implemented. The
WebSocket is closed to cancel generation; no unsupported cancellation request is
invented. Playback queues are cleared and aggregate accounting is persisted.

## Removed and preserved files

Removed obsolete `server/main.py`, its local ignore file and
`system_instructions.txt`. Completely replaced README and third-party notices.
The old browser dependency and browser automation are absent from the new runtime.
Credentials in `server/.env`, any existing browser profile under `server/user_data`,
repository history, license, repository metadata and unrelated files are preserved.
Old local data is ignored and unused. New credentials belong next to the new
configuration. No credentials were read, printed, committed or submitted to an API.

## Google API decisions and compatibility

The reviewed model is `gemini-2.5-flash-native-audio-preview-12-2025`, with default
voice `Kore`, both listed in current official documentation. Native output uses
mono signed little-endian PCM16 at 24 kHz; microphone input uses 16 kHz PCM16.
German comes from system instructions, without a native-audio language-code field.
Server automatic VAD and interruption behavior are configured using Google SDK
fields. Sliding context compression is enabled. No separate cloud speech pipeline
is present. No session resumption or persistent conversation memory is enabled.

The connection iterator is called again after each model turn, preserving the
bidirectional session. Every audio part in a message is processed. Automatic
mode starts listening after the ready chime and greets once per service start.
GoAway and network errors reconnect with bounded backoff while preserving the
last user activity time. The default 30-minute inactivity timeout then returns
to local wake standby. Each complete reply queues a ready chime after its speech;
listening resumes once speech, cue and echo tail drain. Reconnection repeats the
ready cue but not the greeting, and carries no conversation context. Explicit stops and
usage/administrative limits still prevent automatic reconnection.

The official `google-genai==3.6.1` SDK accepted the constructed
`LiveConnectConfig`. This validates schema compatibility, not account access,
remote feature availability, model latency or successful billable operation.
No live API request or microphone access was performed during implementation.

Primary references reviewed:

- [Live API overview](https://ai.google.dev/gemini-api/docs/live)
- [Live capabilities: formats, voices, VAD and usage](https://ai.google.dev/gemini-api/docs/live-guide)
- [Live tools](https://ai.google.dev/gemini-api/docs/live-tools)
- [Live WebSocket reference](https://ai.google.dev/api/live)
- [Session limits](https://ai.google.dev/gemini-api/docs/live-session)
- [Selected model](https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash-native-audio-preview-12-2025)
- [Official Python SDK](https://github.com/googleapis/python-genai)
- [Authentication](https://ai.google.dev/gemini-api/docs/api-key)
- [Google pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-2.5-flash-native-audio)
- [Gemini API terms](https://ai.google.dev/gemini-api/terms)
- [Google Cloud service-specific terms](https://cloud.google.com/terms/service-terms)

## Dependencies and offline speech choice

Direct dependencies are pinned in `requirements.txt`: Google Gen AI, Pydantic,
PyYAML, python-dotenv, NumPy, sounddevice, Vosk and tzdata. Optional LED packages
are separate. NumPy 2.3.5 supports Python 3.11; a newer release requiring Python
3.12 was excluded. Direct package distributions for CPython 3.11/Linux ARM64 were
successfully resolved/downloaded. This does not substitute for installation or
transitive dependency resolution on a physical Pi.

Vosk was chosen because its small German model is listed for Raspberry Pi and
the runtime supports Linux ARM64. The official model was downloaded and loaded
locally; its vocabulary contains both words in “Hey Frieda”, but not “Frieds”. Full-vocabulary
recognition avoids biasing unrelated speech into a narrow wake grammar, but uses
more CPU than a specialized wake model. openWakeWord's documented pretrained
support is English, so no German pretrained wake phrase was assumed. Unknown
configured wake words fail startup and require model adaptation or another phrase.

## Financial and reliability decisions

Pricing is separate and dated; it uses only the selected Google model's published
paid rates. Input/context and output modalities, cached subsets, reasoning and
tool prompt counts are tracked. Sparse usage reports with omitted zero counters
are supported. Missing modality/direction information is retained as unclassified
tokens and conservatively priced at the highest applicable Google rate. Invalid
counts or unsupported explicit modalities fail closed. Repeated or
cumulative provider reports and separate thought charging can overestimate cost;
the ledger is a conservative estimate, not the provider invoice.

A visible per-session reserve accounts conservatively for final/delayed reporting.
Daily/monthly limits and daily interaction duration are checked continuously.
Aggregates use calendar days in Europe/Berlin; elapsed time is split at midnight.
Atomic fsync checkpoints and an in-flight marker survive restart. Unfinished,
unpriced or uncertain use is marked in the ledger for accounting, without
blocking subsequent sessions. Reconciliation is an optional accounting adjustment.
No application limit is represented as a guaranteed provider billing cap.

## Verification results

- Offline suite: **49 tests passed** using Python 3.12 on Windows.
- Google SDK session schema: accepted without a network request.
- Default YAML, prompt and pricing validation: passed.
- Official German model loading, configured phrase vocabulary and four seconds
  of silent PCM with no false wake activation: passed.
- Direct dependency distributions for Python 3.11/Linux ARM64: available.
- Installer shell syntax checked with Git Bash; no Pi installation executed.
- Source diff whitespace and obsolete-provider/runtime-reference checks performed.

Tests cover no API session in standby, new-frame-only streaming, native audio
parts, interruptions, local/model/transcription stop, administrative revocation,
invalid config, inactivity, session/daily/financial limits, unknown reports,
network failures, automatic activation, reactivation, durable accounting,
cache/context/thought pricing, day/month/DST boundaries and bounded audio buffers.

Follow-up for the reported greeting shutdown: 44 targeted usage, session and SDK
tests passed, including SDK prompt-only reports with omitted output counters,
missing modality/direction breakdowns, empty-report watchdog behavior, sanitized
rejection diagnostics and greeting audio playback with sparse metadata. These
checks used mocked sessions, not a live API or physical speakers. Existing
incomplete-usage records are preserved; they no longer lock activation.

A subsequent RuntimeError investigation identified two local audio risks: known
PortAudio buffer-gap/priming flags permanently disabled capture, and generated
responses exceeding ten seconds of queued audio hit the playback resource limit.
Known callback flags are now counted as recoverable warnings, the default
requested latency is 100 ms with host-selected output block size, and the bounded
playback allowance defaults to 60 seconds. Local failures and numeric provider
codes now include a safe task stage in the final session log. 56 targeted audio,
session, usage and SDK regression tests passed. The original RuntimeError message
was not retained, so its precise cause cannot be established retrospectively;
real laptop playback and Pi hardware still need verification. No existing usage
records were removed and no live API session was opened during these checks.

The automatic unknown-usage lockout and its configuration option have been
removed at the user's request. Existing `unknown_usage` flags remain informational
and no longer require a billing confirmation to resume conversations. Usage
records, reserves, spending limits, time limits and deployment gates are retained.
Optional reconciliation remains available for correcting accounting totals, with
clear command-line validation for invalid amounts. 62 targeted usage, session,
admin, audio and SDK tests passed, including reactivation with a previously
persisted incomplete-usage flag and after a failed session, preserving old totals,
and continued enforcement of spending and duration limits.

Usage checkpoint access errors no longer terminate a conversation. Atomic writes
use unique sibling temporary files, clean failed temporary writes where possible,
and preserve the previous JSON if replacement fails. Periodic duration updates
are batched to one per second; session/usage boundaries request immediate writes.
Failed writes retain the latest aggregates in RAM and retry on subsequent active
or standby iterations with a one-second delay, plus a final shutdown attempt.
Warnings expose only the fixed filesystem operation and numeric OS codes; recovery
is logged. A persistent failure through process exit can lose changes since the
last successful checkpoint. Administrative control changes still fail explicitly
if their write cannot be committed. The latest targeted audio, session, usage,
admin and SDK suite passed **71 tests**, including a simulated file lock during
interruption, delayed persistence, no duplicate charges and optional adjustment
failure reporting. No real API call or audio-device capture was used for these
checks, and the original Windows lock was not reproduced against the live ledger.

## Remaining verification and blockers

All 30 [hardware acceptance checks](hardware_acceptance.md) remain pending. Pi
boot, systemd hardening, audio permissions, actual duplex latency, CPU/RAM load,
German acoustic recognition, ambient false activations, hardware AEC, optional
LED/lgpio and real network behavior require the target device. The native audio
connection check is provided but has not been run with an authorized account.

Hardware AEC is externally supplied; setting a flag cannot implement it. Without
verified AEC, adult tests can use half duplex with interruptions disabled. A
farewell recording is optional and not bundled. Provider session limits may end
a conversation early. Network or API failures terminate the current session;
another wake phrase can activate it again if the usual prerequisites permit.

**Child-facing deployment remains blocked.** No Google authorization covering
the intended under-18 use, customer agreement, retention verification, parental
verification or German/EU legal review was supplied. Standard Developer API terms
do not permit the intended audience. Default live access and all approval flags
remain disabled. See [deployment review](deployment.md). The implementation does
not claim technical completion of hardware acceptance or production approval.
