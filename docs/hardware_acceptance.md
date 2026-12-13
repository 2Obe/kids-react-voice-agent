# Hardware acceptance: Raspberry Pi 4/5, OS Lite ARM64

All rows are **pending hardware verification**. Run offline rows locally and
Google interaction rows only as authorized adult technical tests until all child
prerequisites are satisfied. Record Pi model, OS, Python/library versions, USB
hardware, network, date, tester, measured latency and pass/fail evidence. Do not
record child audio or conversations for these checks.

| ID | Procedure | Expected result |
| --- | --- | --- |
| T01 | Connect power | Pi boots without local interaction |
| T02 | Complete boot without login | systemd opens configured audio |
| T03 | Observe standby | No Gemini API connection or request |
| T04 | After inactivity, say “Hey Frieda” at intended distances | One reactivation per utterance; listens without another greeting |
| T05 | Speak unrelated German sentences, play TV/room noise | No false activation over the documented interval |
| T06 | Speak after activation | Newly captured PCM reaches Gemini; no preactivation samples |
| T07 | Ask several adult test questions | Each complete reply is followed by one ready chime after speech, then listening resumes |
| T08 | Interrupt response with AEC verified | Queued playback clears promptly; user turn handled |
| T09 | Say “Tschüss Frieda” | Transmission/generation stop; standby resumes |
| T10 | Say “Stopp” during playback and with remote response stalled | Offline detector stops session with measured latency |
| T11 | Remain silent across any provider reconnects | Ends after 30 minutes from last user activity; ordinary speech does not wake it |
| T12 | Set short max session duration | Conversation terminates at the upper bound |
| T13 | Seed aggregate near daily duration limit | Active session stops and new activation blocked |
| T14 | Seed aggregate near monthly budget | API use prevented with reserve; document delayed-cost overshoot |
| T15 | Disconnect network before/during session | No standby uploads; active failure closes and incomplete accounting is recorded without locking activation |
| T16 | Restore network | Automatic startup retries; a new wake phrase can reactivate if prerequisites and recorded usage limits permit |
| T17 | Restart Pi during/after conversation | Aggregates persist; unfinished accounting is marked incomplete without blocking new conversations |
| T18 | Edit external system prompt | Next session uses new instructions without storing conversation |
| T19 | Change supported configured voice | Current session ends; next activation uses selected voice |
| T20 | Disable with SSH admin command | Current transmission stops; future activation blocked |
| T21 | Revoke privacy/provider declaration | Active session ends and future live access blocked |
| T22 | Inspect journal/filesystem | No audio, transcripts, API keys, raw SDK errors or request URLs |
| T23 | Kill application process | systemd restarts it; aggregates persist and incomplete estimates do not lock activation |
| T24 | Inspect standby network traffic externally | No Google API requests or microphone uploads |
| T25 | Let assistant speak at intended volume | AEC prevents self-responses and false speech activity |
| T26 | Have assistant say wake phrase | No second session; detector remains in conversation mode |
| T27 | End conversation then wake after cooldown | Fresh conversation starts if prerequisites/usage allow |
| T28 | Boot with automatic activation and delayed Wi-Fi | Startup chime, automatic connection and one greeting; ready chime after greeting and on later listening connections, without another greeting |
| T29 | Boot without USB audio; unplug during conversation | Safe startup failure/restart; active errors stop transmission |
| T30 | Stop service over SSH during greeting/playback/connect | Microphone/API close, no further generation; clean process exit |

Also test the optional LED (on whenever capture is open), hardware mute, Linux
ownership after admin updates, timezone/DST rollover, missing credentials,
malformed config/control and a 24-hour standby soak measuring CPU/RAM and false
activations. AEC, local stop reliability, Pi 5 lgpio, installation and the systemd
sandbox cannot be validated by SDK mocks.

For storage resilience, temporarily deny replacement of the usage ledger while
interrupting speech, then restore access. Expect a `usage_checkpoint_deferred`
warning without a dropped conversation, working interruption handling, followed
by `usage_checkpoint_recovered` and correct persisted totals. This fault was
tested with simulated file errors; OneDrive locking on the actual laptop and
filesystem behavior on the Pi still require manual verification.
