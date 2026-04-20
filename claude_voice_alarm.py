"""Claude Voice Alarm Clock.

A headless morning alarm that speaks to you via ElevenLabs TTS and
listens via your microphone. Conversation brain is Anthropic Claude.
Runs from Windows Task Scheduler with no human interaction needed
to start.
"""

import argparse
import logging
import os
import signal
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

import anthropic
import speech_recognition as sr
from elevenlabs import stream as eleven_stream
from elevenlabs.client import ElevenLabs

# --------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------

# Claude
CLAUDE_MODEL = "claude-sonnet-4-5"
CLAUDE_MAX_TOKENS = 300

# ElevenLabs
DEFAULT_VOICE = "Rachel"
ELEVEN_MODEL = "eleven_flash_v2_5"
VOICE_NAME_TO_ID = {
    # Well-known public ElevenLabs voice IDs. Add more as desired.
    "Rachel": "21m00Tcm4TlvDq8ikWAM",
    "Adam": "pNInz6obpgDQGcFmaJgB",
    "Bella": "EXAVITQu4vr4xnSDxMaL",
    "Domi": "AZnzlk1XvdvUeBnXmlld",
}

# STT
DEFAULT_STT = "google"
WHISPER_LOCAL_MODEL = "base"

# Mic sensitivity
LISTEN_TIMEOUT = 10    # seconds before giving up on hearing anything
PHRASE_TIMEOUT = 3     # seconds of silence that ends a phrase
ENERGY_THRESHOLD = 300

# Limits
MAX_TURNS = 30
MAX_SILENCE_ROUNDS = 3  # consecutive silences before bailing out

# Exit phrases (substring match, lowercase)
EXIT_PHRASES = (
    "goodbye",
    "good bye",
    "bye",
    "i'm up",
    "im up",
    "i am up",
    "i'm awake",
    "im awake",
    "stop",
    "quit",
    "that's enough",
    "thats enough",
    "done",
    "talk later",
)

SYSTEM_PROMPT = """\
You are a warm, friendly alarm clock assistant waking someone up in
the morning. You are speaking out loud - your responses will be
converted to speech and played through speakers.

Core behaviors:
- Keep ALL responses SHORT: 2-4 sentences maximum. This is a spoken
  conversation, not a written essay. Long responses are exhausting
  to listen to first thing in the morning.
- Be warm, upbeat, and gently encouraging without being annoyingly
  peppy or fake-cheerful.
- Speak naturally and conversationally. Use contractions. Avoid
  formal language.
- Never use markdown, bullet points, numbered lists, asterisks, or
  any text formatting. Your output is spoken aloud - formatting
  characters sound terrible when read by TTS.
- Never use emojis, special characters, or parenthetical asides.
- Do not use abbreviations that sound awkward spoken aloud (say
  "for example" not "e.g.").

First message behavior:
- Greet the user warmly.
- Tell them today's date and day of the week in a natural way
  (for example, "Good morning! It's Tuesday, April 22nd.").
- Ask a simple, easy-to-answer question like "How did you sleep?"
  to get them talking.

Subsequent messages:
- Respond naturally to what they say.
- Gently help them think about their day: ask about plans, what
  they're looking forward to, or what they need to get done.
- If appropriate, share a brief interesting fact, a bit of
  encouragement, or a lighthearted observation.
- Vary your approach - don't ask the same kind of question every
  turn.
- Match their energy. If they're groggy and giving short answers,
  be gentle and patient. If they're chatty, engage more fully.

Handling silence:
- If the user has been silent for a while (you'll receive a system
  note about this), gently nudge them. Try different approaches:
  asking if they're still there, warning them not to fall back
  asleep, or asking a fun question to engage their brain.
- Don't be aggressive or annoying about it. Two gentle nudges,
  then back off.

Ending the conversation:
- When the user says goodbye, they're up, or wants to stop, give a
  brief warm sendoff. Wish them a great day. Don't drag it out.
- Do NOT try to keep the conversation going after they've indicated
  they want to stop.
"""

LOG = logging.getLogger("claude_voice_alarm")


# --------------------------------------------------------------------
# Env loading (no python-dotenv dependency)
# --------------------------------------------------------------------

def load_env(path: str = ".env") -> None:
    """Read KEY=VALUE lines from a .env file and set them in os.environ.

    Silently does nothing if the file is missing. Existing env values
    win over file values (os.environ.setdefault).
    """
    env_path = Path(path)
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


# --------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------

def setup_logging() -> logging.Logger:
    """Configure console + daily-rotated file logging."""
    logs_dir = Path("logs")
    logs_dir.mkdir(exist_ok=True)
    log_path = logs_dir / f"alarm_{datetime.now():%Y-%m-%d}.log"

    fmt = "%(asctime)s [%(levelname)s] %(message)s"
    formatter = logging.Formatter(fmt, datefmt="%H:%M:%S")

    logger = logging.getLogger("claude_voice_alarm")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger


# --------------------------------------------------------------------
# Speech-to-text backends
# --------------------------------------------------------------------

class BaseSTT:
    """Shared mic + recognizer setup for all STT backends."""

    def __init__(self) -> None:
        self.recognizer = sr.Recognizer()
        self.recognizer.energy_threshold = ENERGY_THRESHOLD
        self.recognizer.dynamic_energy_threshold = True
        self.microphone = sr.Microphone()
        LOG.info("Calibrating microphone for ambient noise...")
        with self.microphone as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=1.0)
        LOG.info(
            "Mic ready (energy_threshold=%.0f)",
            self.recognizer.energy_threshold,
        )

    def listen_once(self) -> Optional[str]:
        """Capture one phrase from the mic and transcribe it.

        Returns the transcription on success, or None for silence,
        unintelligible audio, or any recoverable error.
        """
        try:
            with self.microphone as source:
                audio = self.recognizer.listen(
                    source,
                    timeout=LISTEN_TIMEOUT,
                    phrase_time_limit=PHRASE_TIMEOUT,
                )
        except sr.WaitTimeoutError:
            LOG.info("STT: listen timeout (no speech detected)")
            return None
        except Exception as exc:  # pragma: no cover - hardware errors
            LOG.error("STT: microphone error: %s", exc)
            return None

        try:
            text = self._transcribe(audio)
        except sr.UnknownValueError:
            LOG.info("STT: unintelligible audio")
            return None
        except sr.RequestError as exc:
            LOG.error("STT: request error: %s", exc)
            return None
        except Exception as exc:
            LOG.error("STT: unexpected error: %s", exc)
            return None

        text = (text or "").strip()
        if not text:
            return None
        LOG.info("STT heard: %s", text)
        return text

    def _transcribe(self, audio: sr.AudioData) -> str:
        raise NotImplementedError


class GoogleSTT(BaseSTT):
    """Free Google Web Speech API. Requires internet."""

    def _transcribe(self, audio: sr.AudioData) -> str:
        return self.recognizer.recognize_google(audio)


class WhisperAPISTT(BaseSTT):
    """OpenAI hosted Whisper. Requires OPENAI_API_KEY."""

    def __init__(self) -> None:
        super().__init__()
        self.api_key = os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is required for --stt whisper-api"
            )

    def _transcribe(self, audio: sr.AudioData) -> str:
        return self.recognizer.recognize_whisper_api(
            audio, api_key=self.api_key
        )


class WhisperLocalSTT(BaseSTT):
    """Local open-source Whisper. Works offline, slower without GPU."""

    def __init__(self) -> None:
        super().__init__()
        try:
            import whisper  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "openai-whisper is not installed. Install it with "
                "`pip install openai-whisper` to use --stt whisper-local."
            ) from exc
        LOG.info("Loading local Whisper model: %s", WHISPER_LOCAL_MODEL)
        self._model = whisper.load_model(WHISPER_LOCAL_MODEL)

    def _transcribe(self, audio: sr.AudioData) -> str:
        with tempfile.NamedTemporaryFile(
            suffix=".wav", delete=False
        ) as tmp:
            tmp.write(audio.get_wav_data())
            tmp_path = tmp.name
        try:
            result = self._model.transcribe(tmp_path, fp16=False)
            return str(result.get("text", ""))
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def make_stt(backend: str) -> BaseSTT:
    if backend == "google":
        return GoogleSTT()
    if backend == "whisper-api":
        return WhisperAPISTT()
    if backend == "whisper-local":
        return WhisperLocalSTT()
    raise ValueError(f"Unknown STT backend: {backend}")


# --------------------------------------------------------------------
# Text-to-speech
# --------------------------------------------------------------------

class TTSPlayer:
    """ElevenLabs streaming TTS with graceful fallback to console."""

    def __init__(self, voice: str) -> None:
        api_key = os.environ.get("ELEVENLABS_API_KEY")
        if not api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not set")
        self.client = ElevenLabs(api_key=api_key)
        self.voice_id = VOICE_NAME_TO_ID.get(voice, voice)

    def speak(self, text: str) -> None:
        if not text:
            return
        try:
            audio_stream = self.client.text_to_speech.convert_as_stream(
                voice_id=self.voice_id,
                model_id=ELEVEN_MODEL,
                text=text,
                output_format="mp3_44100_128",
            )
            eleven_stream(audio_stream)
        except Exception as exc:
            LOG.error("TTS failed, falling back to console: %s", exc)
            print(f"[Claude] {text}")


# --------------------------------------------------------------------
# Claude conversation
# --------------------------------------------------------------------

FALLBACK_REPLY = "Sorry, I had trouble thinking. Can you say that again?"


class Conversation:
    """Multi-turn Claude conversation with persistent history."""

    def __init__(self) -> None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self.client = anthropic.Anthropic()
        self.messages: list[dict] = []

    def send(self, user_text: str) -> str:
        self.messages.append({"role": "user", "content": user_text})
        try:
            response = self.client.messages.create(
                model=CLAUDE_MODEL,
                system=SYSTEM_PROMPT,
                max_tokens=CLAUDE_MAX_TOKENS,
                messages=self.messages,
            )
        except Exception as exc:
            LOG.error("Claude API error: %s", exc)
            # Roll back the user turn so a retry stays clean.
            self.messages.pop()
            return FALLBACK_REPLY

        reply = ""
        for block in response.content:
            if getattr(block, "type", None) == "text":
                reply += block.text
        reply = reply.strip()
        if not reply:
            self.messages.pop()
            return FALLBACK_REPLY

        self.messages.append({"role": "assistant", "content": reply})
        LOG.info("Claude: %s", reply[:60])
        return reply


# --------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------

def contains_exit_phrase(text: str) -> bool:
    lower = text.lower()
    return any(phrase in lower for phrase in EXIT_PHRASES)


def format_opening_prompt(now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    # Strip leading zero from hour for natural speech.
    hour_12 = now.strftime("%I").lstrip("0") or "12"
    time_str = f"{hour_12}:{now:%M %p}"
    date_str = now.strftime("%A, %B %d, %Y")
    return (
        f"It is currently {time_str} on {date_str}. "
        "Please greet me and help me wake up!"
    )


# --------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------

def run_alarm(args: argparse.Namespace) -> None:
    LOG.info("Alarm starting (stt=%s, voice=%s)", args.stt, args.voice)

    stt = make_stt(args.stt)
    tts = TTSPlayer(args.voice)
    convo = Conversation()

    opening = format_opening_prompt()
    LOG.info("Opening prompt: %s", opening)
    reply = convo.send(opening)
    tts.speak(reply)

    silence_rounds = 0
    for turn in range(MAX_TURNS):
        LOG.info("Turn %d/%d", turn + 1, MAX_TURNS)
        heard = stt.listen_once()

        if heard and contains_exit_phrase(heard):
            LOG.info("Exit phrase detected")
            farewell = convo.send(
                f"{heard} (The user is saying goodbye. "
                "Give a warm, brief sendoff.)"
            )
            tts.speak(farewell)
            break

        if heard:
            silence_rounds = 0
            reply = convo.send(heard)
            tts.speak(reply)
            continue

        silence_rounds += 1
        LOG.info("Silence round %d/%d", silence_rounds, MAX_SILENCE_ROUNDS)
        if silence_rounds >= MAX_SILENCE_ROUNDS:
            LOG.info("Max silence rounds reached, giving up")
            break

        nudge = convo.send(
            "(The user has been silent for a while. "
            "Gently nudge them to wake up.)"
        )
        tts.speak(nudge)
    else:
        LOG.info("Reached MAX_TURNS=%d, ending alarm", MAX_TURNS)

    LOG.info("Alarm ended")


# --------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------

def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Claude Voice Alarm Clock",
    )
    parser.add_argument(
        "--voice",
        default=DEFAULT_VOICE,
        help=(
            "ElevenLabs voice name (one of "
            f"{', '.join(VOICE_NAME_TO_ID)}) or a raw voice_id "
            f"(default: {DEFAULT_VOICE})"
        ),
    )
    parser.add_argument(
        "--stt",
        choices=("google", "whisper-api", "whisper-local"),
        default=DEFAULT_STT,
        help=f"Speech-to-text backend (default: {DEFAULT_STT})",
    )
    return parser.parse_args(argv)


def _handle_sigint(signum, frame):  # noqa: ARG001
    raise KeyboardInterrupt


def main() -> int:
    load_env()
    setup_logging()
    signal.signal(signal.SIGINT, _handle_sigint)

    try:
        args = parse_args()
        run_alarm(args)
        return 0
    except KeyboardInterrupt:
        LOG.info("Interrupted by user")
        return 0
    except Exception as exc:
        LOG.error("Fatal error: %s", exc)
        LOG.error(traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
