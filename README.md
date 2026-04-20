# Claude Voice Alarm Clock

An autonomous morning alarm clock powered by a live voice
conversation with Claude. Windows Task Scheduler wakes your PC at a
scheduled time, the script launches automatically, and Claude greets
you through your speakers. You respond with your voice from across
the room. No buttons. No phone. No interaction to start.

```
┌─────────────────────────────────────────────┐
│           Windows Task Scheduler            │
│  (wakes PC from sleep, launches script)     │
└──────────────────┬──────────────────────────┘
                   │
                   v
┌─────────────────────────────────────────────┐
│         claude_voice_alarm.py               │
│                                             │
│  ┌───────────┐   ┌──────────┐   ┌────────┐  │
│  │  STT      │   │  Claude  │   │  TTS   │  │
│  │  (Mic →   │──>│  API     │──>│ (Text  │  │
│  │   Text)   │   │ (Sonnet) │   │  → Spk)│  │
│  └───────────┘   └──────────┘   └────────┘  │
│                                             │
│  Loop:                                      │
│  1. Claude speaks (TTS → speakers)          │
│  2. Listen for user speech (Mic → STT)      │
│  3. Send transcription to Claude API        │
│  4. Repeat until goodbye or max turns       │
└─────────────────────────────────────────────┘
```

## Prerequisites

- **Windows 10/11** (setup_task.bat uses `schtasks`)
- **Python 3.9+**
- **ffmpeg** on PATH — required by `pydub` and the ElevenLabs
  streaming player. Install via `winget install ffmpeg` or from
  [ffmpeg.org](https://ffmpeg.org).
- **mpv or ffplay** on PATH — `elevenlabs.stream` uses one of these
  for low-latency playback. `ffplay` ships with ffmpeg.
- **API keys:**
  - [Anthropic](https://console.anthropic.com/) (required)
  - [ElevenLabs](https://elevenlabs.io/) (required)
  - [OpenAI](https://platform.openai.com/) (optional, only for
    `--stt whisper-api`)
- A working **microphone** and **speakers**.

## Setup

1. **Clone and enter the repo:**
   ```
   git clone <your-repo-url>
   cd Agent-Voiced-Alarm-Clock
   ```

2. **Create a virtual environment and install dependencies:**
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   If `pip install PyAudio` fails on Windows, install a prebuilt
   wheel: `pip install pipwin && pipwin install pyaudio`, or grab
   a wheel from
   [Christoph Gohlke's archive](https://www.lfd.uci.edu/~gohlke/pythonlibs/#pyaudio).

3. **Add your API keys:**
   ```
   copy .env.example .env
   notepad .env
   ```

4. **Test manually** (during the day, not in bed):
   ```
   python claude_voice_alarm.py
   ```
   Claude should greet you; speak a reply; say "goodbye" to end.

5. **Schedule it:** right-click `setup_task.bat` and choose
   **Run as administrator**. Then open Task Scheduler
   (`taskschd.msc`), find `ClaudeVoiceAlarm` and
   `ClaudeVoiceAlarmWake`, and for each one check
   **Conditions → Wake the computer to run this task**. Windows
   requires this flag to be set through the UI — `schtasks` cannot
   set it.

## Customization

- **Alarm time:** edit `ALARM_TIME` / `WAKE_TIME` at the top of
  [setup_task.bat](setup_task.bat) and re-run as admin.
- **Voice:** pass `--voice <name_or_id>`. Built-in names in
  `VOICE_NAME_TO_ID`: Rachel, Adam, Bella, Domi. Or paste any
  ElevenLabs voice_id directly.
- **STT backend:** `--stt {google,whisper-api,whisper-local}`.
  Default is `google` (free, requires internet). `whisper-api` is
  paid + most accurate. `whisper-local` is free + offline but
  slower.
- **Personality:** rewrite the `SYSTEM_PROMPT` constant in
  [claude_voice_alarm.py](claude_voice_alarm.py).
- **Mic sensitivity:** tune `ENERGY_THRESHOLD`, `LISTEN_TIMEOUT`,
  and `PHRASE_TIMEOUT` at the top of the script.
- **Conversation length cap:** change `MAX_TURNS`.

## Cost estimate

A typical 5-minute morning chat:

- **Claude Sonnet 4.5:** ~$0.01–0.05 per morning. Responses are
  capped at 300 tokens, and history for a 5-minute conversation is
  small.
- **ElevenLabs Flash v2.5:** ~$0.05–0.30 per morning depending on
  how much Claude talks. The free tier (10k characters/month) is
  enough for about 5–10 mornings; the Starter tier
  (~$5/month, 30k chars) covers daily use.
- **Total:** well under $15/month of daily use for most people.

## Troubleshooting

- **"PyAudio install fails"** — see step 2 above; use a prebuilt
  wheel.
- **"Mic not detected"** — check Windows privacy settings allow
  desktop apps to use the mic. Confirm the default input device is
  correct in Sound Settings.
- **"No audio plays"** — `elevenlabs.stream` needs `mpv` or
  `ffplay` on PATH. Install ffmpeg; then `ffplay -version` should
  work from any terminal. If it still fails, the script falls back
  to printing the text to the console/log.
- **"PC doesn't wake from sleep"** — verify both scheduled tasks
  have the **Wake the computer to run this task** checkbox set.
  Run `powercfg /waketimers` in an admin prompt to confirm the
  wake timer is armed. In Settings → Power & battery → additional
  power settings, make sure wake timers are not disabled.
- **"ElevenLabs free-tier exhausted"** — switch voices or upgrade
  the plan.
- **"It spoke but I didn't hear it"** — check the default
  playback device and volume. The log file shows what was sent to
  TTS so you can confirm it fired.

## Logs

Every run writes to `logs/alarm_YYYY-MM-DD.log` (also streamed to
stdout). The log shows each STT transcription, the first 60
characters of each Claude response, and any errors.

## Uninstall

```
schtasks /Delete /TN "ClaudeVoiceAlarm" /F
schtasks /Delete /TN "ClaudeVoiceAlarmWake" /F
```

Then just delete the repo folder. `.env` and `logs/` are
`.gitignore`d, so nothing sensitive lingers in version control.
