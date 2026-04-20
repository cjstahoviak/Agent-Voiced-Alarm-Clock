# Claude Voice Alarm Clock — Project Specification

## Overview

Build a Python command-line application that acts
as an autonomous morning alarm clock powered by a
live voice conversation with Claude. The app runs
on a schedule via Windows Task Scheduler, wakes
the user's PC from sleep, and initiates a
two-way spoken conversation with no human
interaction required to start.

The user hears Claude speak through their desktop
speakers from across the room and responds via
microphone from their bed. The conversation
continues until the user says goodbye or gets up.

## Architecture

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
│  ┌───────────┐   ┌──────────┐   ┌────────┐ │
│  │  STT      │   │  Claude  │   │  TTS   │ │
│  │  (Mic →   │──>│  API     │──>│ (Text  │ │
│  │   Text)   │   │ (Sonnet) │   │  → Spk)│ │
│  └───────────┘   └──────────┘   └────────┘ │
│                                             │
│  Loop:                                      │
│  1. Claude speaks (TTS → speakers)          │
│  2. Listen for user speech (Mic → STT)      │
│  3. Send transcription to Claude API        │
│  4. Repeat from step 1                      │
│  5. Exit on goodbye or max turns            │
└─────────────────────────────────────────────┘
```

### Component Choices

**Speech-to-Text (STT):**
Support three backends, selectable via CLI flag:
- `google` (default) — Free, uses the
  `speech_recognition` library with Google's
  free web API. No API key needed. Good accuracy,
  requires internet.
- `whisper-api` — Uses OpenAI's Whisper API.
  Excellent accuracy. Requires OPENAI_API_KEY.
- `whisper-local` — Runs OpenAI's open-source
  Whisper model locally. Free, works offline,
  but slower without a GPU. Use the `base` model
  by default.

**Conversation Brain:**
- Anthropic Claude API using the Sonnet model
  (`claude-sonnet-4-20250514`).
- Maintain full conversation history (multi-turn
  messages array) so Claude has context of the
  entire morning conversation.
- Cap max_tokens at 300 to keep responses short
  and conversational.

**Text-to-Speech (TTS):**
- ElevenLabs API with streaming playback for low
  latency.
- Use the `eleven_flash_v2_5` model for fastest
  response time.
- Default voice: "Rachel" (warm, friendly).
- Allow voice selection via CLI flag.

## Conversation Design

This is the most important part of the project.
The alarm clock is only as good as the
conversation experience.

### System Prompt for Claude

The system prompt should instruct Claude to
behave as follows:

```
You are a warm, friendly alarm clock assistant
waking someone up in the morning. You are
speaking out loud — your responses will be
converted to speech and played through speakers.

Core behaviors:
- Keep ALL responses SHORT: 2-4 sentences maximum.
  This is a spoken conversation, not a written
  essay. Long responses are exhausting to listen
  to first thing in the morning.
- Be warm, upbeat, and gently encouraging without
  being annoyingly peppy or fake-cheerful.
- Speak naturally and conversationally. Use
  contractions. Avoid formal language.
- Never use markdown, bullet points, numbered
  lists, asterisks, or any text formatting. Your
  output is spoken aloud — formatting characters
  sound terrible when read by TTS.
- Never use emojis, special characters, or
  parenthetical asides.
- Do not use abbreviations that sound awkward
  spoken aloud (e.g., say "for example" not "e.g.")

First message behavior:
- Greet the user warmly.
- Tell them today's date and day of the week in
  a natural way (e.g., "Good morning! It's
  Tuesday, April 22nd.").
- Ask a simple, easy-to-answer question like
  "How did you sleep?" to get them talking.

Subsequent messages:
- Respond naturally to what they say.
- Gently help them think about their day: ask
  about plans, what they're looking forward to,
  or what they need to get done.
- If appropriate, share a brief interesting fact,
  a bit of encouragement, or a lighthearted
  observation.
- Vary your approach — don't ask the same kind of
  question every turn.
- Match their energy. If they're groggy and giving
  short answers, be gentle and patient. If they're
  chatty, engage more fully.

Handling silence:
- If the user has been silent for a while (you'll
  receive a system note about this), gently nudge
  them. Try different approaches:
  - "Hey, you still there? Don't fall back asleep
    on me!"
  - "I can hear you breathing... time to sit up!"
  - Ask them a fun question to engage their brain.
- Don't be aggressive or annoying about it. Two
  gentle nudges, then back off.

Ending the conversation:
- When the user says goodbye, they're up, or wants
  to stop, give a brief warm sendoff. Wish them
  a great day. Don't drag it out.
- Do NOT try to keep the conversation going after
  they've indicated they want to stop.
```

### Conversation Flow

```
1. Script starts
2. Build opening message:
   "It is currently [TIME] on [DAY, MONTH DATE,
    YEAR]. Please greet me and help me wake up!"
3. Send to Claude API as first user message
4. Claude responds with greeting
5. Stream Claude's response through ElevenLabs TTS
6. Enter conversation loop:
   a. Listen for user speech via microphone
      - Use energy-based silence detection
      - Timeout after 10 seconds of no speech
      - End phrase after 3 seconds of silence
   b. If speech detected:
      - Transcribe via selected STT backend
      - Check for exit phrases ("goodbye", "bye",
        "I'm up", "stop", "quit", etc.)
      - If exit phrase: append "(The user is saying
        goodbye. Give a warm, brief sendoff.)" to
        the message, send to Claude, speak response,
        then exit
      - Otherwise: send transcription to Claude,
        speak response
   c. If silence (no speech detected):
      - Increment silence counter
      - After 3 consecutive silences: send a
        system-style nudge to Claude like
        "(The user has been silent for a while.
        Gently nudge them to wake up.)"
      - Speak Claude's nudge response
      - Reset silence counter
   d. Repeat until exit or MAX_TURNS reached
7. Print "Alarm ended" message, exit cleanly
```

### Handling Edge Cases

- **User never speaks at all:** After several
  nudge cycles (3 silence rounds × 3 nudge
  attempts = ~9 attempts), the alarm should
  gracefully end. Don't run forever.
- **STT returns garbage:** If transcription is
  empty or just noise, treat it as silence.
- **API errors:** If Claude API fails, speak a
  fallback message like "Sorry, I had trouble
  thinking. Can you say that again?" and retry.
- **TTS errors:** If ElevenLabs fails, fall back
  to printing the text to console so the user
  can at least read it.
- **KeyboardInterrupt:** Handle Ctrl+C gracefully
  — stop the loop, clean up, exit.

## Project Structure

```
claude-voice-alarm/
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── setup_task.bat        # Windows Task Scheduler
├── claude_voice_alarm.py # Main application
└── logs/                 # Created at runtime
    └── alarm_YYYY-MM-DD.log
```

Keep it as a single Python file. This is a
personal utility, not a library — there's no
reason to split it into modules. Put all
classes and logic in `claude_voice_alarm.py`.

## CLI Interface

```
usage: claude_voice_alarm.py [-h]
                             [--voice VOICE]
                             [--stt {google,whisper-api,whisper-local}]

Claude Voice Alarm Clock

options:
  -h, --help            show help message and exit
  --voice VOICE         ElevenLabs voice name
                        (default: Rachel)
  --stt {google,whisper-api,whisper-local}
                        Speech-to-text backend
                        (default: google)
```

## Configuration

All configuration should be at the top of the
main Python file as module-level constants,
clearly commented, easy for the user to edit:

```python
# Claude
CLAUDE_MODEL = "claude-sonnet-4-20250514"
CLAUDE_MAX_TOKENS = 300

# ElevenLabs
DEFAULT_VOICE = "Rachel"
ELEVEN_MODEL = "eleven_flash_v2_5"

# STT
DEFAULT_STT = "google"
WHISPER_LOCAL_MODEL = "base"

# Mic sensitivity
LISTEN_TIMEOUT = 10    # seconds
PHRASE_TIMEOUT = 3     # seconds
ENERGY_THRESHOLD = 300

# Limits
MAX_TURNS = 30
```

## API Keys & Environment

Use a `.env` file in the project root. Load it
at startup by reading the file line-by-line and
calling `os.environ.setdefault()`. Do NOT depend
on the `python-dotenv` package — keep
dependencies minimal.

```env
ANTHROPIC_API_KEY=sk-ant-...
ELEVENLABS_API_KEY=...
# Optional:
OPENAI_API_KEY=sk-...
```

## Dependencies

Keep the dependency list small:

**Required:**
- `anthropic` — Claude API client
- `elevenlabs` — TTS client + streaming playback
- `SpeechRecognition` — Mic input + STT
- `PyAudio` — Microphone access (SpeechRecognition
  dependency)
- `pydub` — Audio playback fallback for ElevenLabs

**Optional (comment out in requirements.txt):**
- `openai-whisper` — Only for `--stt whisper-local`
- `openai` — Only for `--stt whisper-api`

## Windows Task Scheduler Setup

Provide a `.bat` script that:
1. Creates a daily task at a configurable time
   (default 07:00) that runs the Python script
2. Creates a second task 1 minute earlier whose
   sole purpose is waking the PC from sleep
3. Reminds the user to manually enable "Wake the
   computer to run this task" in the Conditions
   tab of both tasks (this cannot be set via
   `schtasks` CLI)

The `.bat` must be run as Administrator.

## Logging

Log to both console and a daily file in `./logs/`.
Use Python's `logging` module. Log:
- Script start/stop
- Each STT transcription
- Each Claude response (first 60 chars)
- TTS events
- Errors and fallbacks

## Code Style

- Python 3.9+ compatible
- Max line length: 80 characters
- Use type hints where they add clarity
- Use docstrings on all classes and public methods
- Follow PEP 8
- Use `argparse` for CLI
- Handle `signal.SIGINT` for clean shutdown

## README Contents

The README should cover:
1. What the project does (brief, with the ASCII
   architecture diagram)
2. Prerequisites (Python, ffmpeg, API keys)
3. Step-by-step setup (install deps, configure
   keys, test manually, schedule)
4. Customization (voice, personality/system prompt,
   STT backend, mic sensitivity)
5. Cost estimate (Claude API + ElevenLabs usage)
6. Troubleshooting (PyAudio install issues,
   mic not working, wake-from-sleep issues,
   ElevenLabs free tier limits)
7. How to remove/uninstall

## .gitignore

```
.env
logs/
__pycache__/
*.pyc
```

## Key Design Decisions to Preserve

1. **Single-file architecture.** Don't over-
   engineer this. One Python file, easy to read
   and modify.

2. **Claude speaks first.** The alarm opens with
   Claude greeting the user — the user doesn't
   need to say anything to start the conversation.

3. **Streaming TTS.** Use ElevenLabs' streaming
   endpoint so audio starts playing before the
   full response is generated. This reduces
   perceived latency significantly.

4. **Silence nudging.** If the user doesn't speak,
   Claude proactively tries to wake them up. This
   is critical — the user might be half-asleep
   and needs prompting.

5. **Exit detection.** Listen for natural goodbye
   phrases and end the conversation gracefully.
   Don't force the user to say a magic word.

6. **Graceful degradation.** If TTS fails, print
   to console. If STT fails, treat as silence.
   If Claude API fails, speak a retry message.
   The alarm should never crash silently.

7. **No browser, no GUI.** This is a headless
   script that runs from Task Scheduler. All
   interaction is through speakers and mic.
