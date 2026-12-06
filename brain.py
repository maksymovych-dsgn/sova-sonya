"""Мозок Сови: налаштування, звернення до моделі (Gemini або Claude) і розпізнавання голосу.

Спільний для чату в боті (bot.py) і мініапки (server.py).
"""

import asyncio
import logging
import os
import re
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
GROQ_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.6-27b").strip()
# Порядок: Claude (якщо є ключ) → Groq (безкоштовно) → Gemini.
PROVIDER = "claude" if ANTHROPIC_KEY else ("groq" if GROQ_KEY else "gemini")
MODEL = {"claude": CLAUDE_MODEL, "groq": GROQ_MODEL, "gemini": GEMINI_MODEL}[PROVIDER]
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "").strip()  # необов'язково, для голосу
WHISPER_SIZE = os.getenv("WHISPER_MODEL", "small").strip()

SYSTEM_PROMPT = (BASE_DIR / "prompt.md").read_text(encoding="utf-8")

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
log = logging.getLogger("sova")

_claude = None
_http = None


def claude():
    global _claude
    if _claude is None:
        from anthropic import AsyncAnthropic

        _claude = AsyncAnthropic(api_key=ANTHROPIC_KEY)
    return _claude


def http():
    """HTTP-клієнт для Gemini (рідний API Google, приймає ключі AI Studio будь-якого формату)."""
    global _http
    if _http is None:
        import httpx

        _http = httpx.AsyncClient(timeout=90)
    return _http


def to_gemini_format(history: List[dict]) -> List[dict]:
    """Перекладає історію з формату Claude у формат Gemini."""
    contents = []
    for msg in history:
        role = "model" if msg["role"] == "assistant" else "user"
        content = msg["content"]
        parts = []
        if isinstance(content, list):
            for block in content:
                if block["type"] == "image":
                    parts.append({"inline_data": {
                        "mime_type": block["source"].get("media_type", "image/jpeg"),
                        "data": block["source"]["data"],
                    }})
                else:
                    parts.append({"text": block["text"]})
        else:
            parts.append({"text": content})
        contents.append({"role": role, "parts": parts})
    return contents


def to_openai_format(history: List[dict], system_text: str) -> List[dict]:
    """Формат OpenAI-сумісних API (Groq)."""
    messages = [{"role": "system", "content": system_text}]
    for msg in history:
        content = msg["content"]
        if isinstance(content, list):
            parts = []
            for block in content:
                if block["type"] == "image":
                    mt = block["source"].get("media_type", "image/jpeg")
                    parts.append({"type": "image_url",
                                  "image_url": {"url": f"data:{mt};base64,{block['source']['data']}"}})
                else:
                    parts.append({"type": "text", "text": block["text"]})
            content = parts
        messages.append({"role": msg["role"], "content": content})
    return messages


async def _call_groq(history: List[dict], system_text: str) -> str:
    payload = {
        "model": GROQ_MODEL,
        "messages": to_openai_format(history, system_text),
        "max_tokens": 2500,
        "temperature": 0.6,
        "reasoning_format": "hidden",
    }
    headers = {"Authorization": f"Bearer {GROQ_KEY}"}
    url = "https://api.groq.com/openai/v1/chat/completions"
    r = await http().post(url, json=payload, headers=headers)
    if r.status_code == 400 and "reasoning_format" in r.text:
        payload.pop("reasoning_format")
        r = await http().post(url, json=payload, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f"Groq {r.status_code}: {r.text[:500]}")
    text = (r.json()["choices"][0]["message"].get("content") or "")
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


async def call_model(history: List[dict], extra_system: str = "", system: Optional[str] = None) -> str:
    """Надсилає історію моделі й повертає текст відповіді."""
    system_text = (system if system is not None else SYSTEM_PROMPT)
    if extra_system:
        system_text += "\n\n" + extra_system

    if PROVIDER == "claude":
        response = await claude().messages.create(
            model=CLAUDE_MODEL,
            max_tokens=900,
            system=system_text,
            messages=history,
        )
        return "".join(b.text for b in response.content if b.type == "text").strip()

    if PROVIDER == "groq":
        return await _call_groq(history, system_text)

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": to_gemini_format(history),
        "generationConfig": {"maxOutputTokens": 2500},
    }
    r = await http().post(url, json=payload, headers={"x-goog-api-key": GEMINI_KEY})
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:500]}")
    data = r.json()
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def trim(history: List[dict], max_len: int = 40) -> List[dict]:
    """Обрізає історію, щоб вона завжди починалась з повідомлення дитини."""
    history = history[-max_len:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


# ---------- Голос ----------

_whisper_model = None


def _transcribe_local(path: str) -> str:
    """Розпізнає мову на самому комп'ютері (безкоштовно)."""
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel

        log.info("Завантажую модель розпізнавання мови (лише перший раз)...")
        _whisper_model = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8")
    segments, _ = _whisper_model.transcribe(path, language="uk", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


async def _transcribe_openai(path: str) -> str:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=OPENAI_KEY)
    with open(path, "rb") as f:
        result = await client.audio.transcriptions.create(model="whisper-1", file=f, language="uk")
    return result.text.strip()


async def transcribe(path: str) -> str:
    """Перетворює аудіофайл на текст. Повертає порожній рядок, якщо не вийшло."""
    try:
        if OPENAI_KEY:
            return await _transcribe_openai(path)
        return await asyncio.to_thread(_transcribe_local, path)
    except Exception:
        log.exception("Не вдалося розпізнати голос")
        return ""
