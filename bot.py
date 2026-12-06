"""Сова Соня — Telegram-бот, що допомагає дітям 1–4 класу з домашкою.

Не дає готових відповідей: веде дитину по кроках.
Мозок — Claude (якщо є ANTHROPIC_API_KEY) або безкоштовний Gemini (GEMINI_API_KEY).
"""

import asyncio
import base64
import logging
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from telegram import BotCommand, KeyboardButton, MenuButtonCommands, ReplyKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5").strip()
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
# Якщо є ключ Claude — працюємо на Claude, інакше на безкоштовному Gemini.
PROVIDER = "claude" if ANTHROPIC_KEY else "gemini"
MODEL = CLAUDE_MODEL if PROVIDER == "claude" else GEMINI_MODEL
OPENAI_KEY = os.getenv("OPENAI_API_KEY", "").strip()  # необов'язково
WHISPER_SIZE = os.getenv("WHISPER_MODEL", "small").strip()
MAX_HISTORY = 40  # скільки останніх повідомлень пам'ятає бот в одній розмові

SYSTEM_PROMPT = (BASE_DIR / "prompt.md").read_text(encoding="utf-8")

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("sova")

_llm = None


def llm():
    """Клієнт Claude (створюється при першому зверненні)."""
    global _llm
    if _llm is None:
        from anthropic import AsyncAnthropic

        _llm = AsyncAnthropic(api_key=ANTHROPIC_KEY)
    return _llm


_http = None


def http():
    """HTTP-клієнт для Gemini (рідний API Google, приймає ключі AI Studio будь-якого формату)."""
    global _http
    if _http is None:
        import httpx

        _http = httpx.AsyncClient(timeout=60)
    return _http


def to_gemini_format(history: list[dict]) -> list[dict]:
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


async def call_model(history: list[dict]) -> str:
    if PROVIDER == "claude":
        response = await llm().messages.create(
            model=CLAUDE_MODEL,
            max_tokens=700,
            system=SYSTEM_PROMPT,
            messages=history,
        )
        return "".join(b.text for b in response.content if b.type == "text").strip()

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": to_gemini_format(history),
        "generationConfig": {"maxOutputTokens": 2000},
    }
    r = await http().post(url, json=payload, headers={"x-goog-api-key": GEMINI_KEY})
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:500]}")
    data = r.json()
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

# Кнопки під полем вводу (працюють однаково на Android, iPhone і в десктопі)
BTN_NEW = "📝 Нове завдання"
BTN_REPORT = "📋 Звіт для батьків"
BTN_HELP = "❓ Як це працює"
KEYBOARD = ReplyKeyboardMarkup(
    [[KeyboardButton(BTN_NEW), KeyboardButton(BTN_REPORT)], [KeyboardButton(BTN_HELP)]],
    resize_keyboard=True,
    is_persistent=True,
    input_field_placeholder="Напиши або сфотографуй завдання",
)

HELP_TEXT = (
    "Я Сова Соня 🦉 Допомагаю з домашкою для 1–4 класу.\n\n"
    "Як мною користуватись:\n"
    "• Надішли завдання: напиши його, сфотографуй або скажи голосом.\n"
    "• Я не даю готову відповідь, а розв'язую разом з тобою, крок за кроком.\n"
    "• «📝 Нове завдання» — почати наступне завдання з чистого аркуша.\n"
    "• «📋 Звіт для батьків» — коротко: що робили, що вийшло, де було важко."
)

# Історія розмов у пам'яті: chat_id -> список повідомлень.
# Для MVP цього достатньо; після перезапуску бота історія очищується.
histories: dict[int, list[dict]] = {}


def trim(history: list[dict]) -> list[dict]:
    """Обрізає історію, щоб вона завжди починалась з повідомлення дитини."""
    history = history[-MAX_HISTORY:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


async def ask_sova(chat_id: int, content) -> str:
    history = histories.setdefault(chat_id, [])
    history.append({"role": "user", "content": content})
    history[:] = trim(history)

    try:
        answer = await call_model(history)
    except Exception:
        log.exception("Помилка моделі (%s)", PROVIDER)
        history.pop()  # не зберігаємо повідомлення, на яке не вдалося відповісти
        return "Ой, у мене щось зламалось 🦉 Спробуй, будь ласка, ще раз за хвилинку."

    if not answer:
        answer = "Хм, давай ще раз. Напиши, будь ласка, що в тебе в завданні?"
    history.append({"role": "assistant", "content": answer})
    return answer


async def reply(update: Update, context: ContextTypes.DEFAULT_TYPE, content) -> None:
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    answer = await ask_sova(chat_id, content)
    await update.message.reply_text(answer, reply_markup=KEYBOARD)


async def send(update: Update, text: str) -> None:
    await update.message.reply_text(text, reply_markup=KEYBOARD)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    histories.pop(update.effective_chat.id, None)
    await reply(update, context, "Привіт!")


async def new_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    histories.pop(update.effective_chat.id, None)
    await reply(update, context, "Привіт! У мене нове завдання.")


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not histories.get(update.effective_chat.id):
        await send(update, "Ми ще нічого не робили сьогодні 🦉 Надішли завдання!")
        return
    await reply(update, context, "/звіт")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send(update, HELP_TEXT)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.strip()
    if text == BTN_NEW:
        return await new_task(update, context)
    if text == BTN_REPORT:
        return await report(update, context)
    if text == BTN_HELP:
        return await help_cmd(update, context)
    await reply(update, context, text)


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    photo = update.message.photo[-1]  # найбільший розмір
    file = await photo.get_file()
    data = await file.download_as_bytearray()
    image_b64 = base64.standard_b64encode(bytes(data)).decode("ascii")

    content = [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64},
        },
        {
            "type": "text",
            "text": update.message.caption or "Ось моє завдання.",
        },
    ]
    await reply(update, context, content)

    # Щоб історія не роздувалась, у пам'яті лишаємо текст замість картинки.
    history = histories.get(update.effective_chat.id, [])
    for msg in history:
        if msg["content"] is content:
            msg["content"] = "(Дитина надіслала фото завдання.) " + content[1]["text"]


_whisper_model = None


def transcribe_local(path: str) -> str:
    """Розпізнає мову на самому комп'ютері (безкоштовно, без інтернету)."""
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel

        log.info("Завантажую модель розпізнавання мови (лише перший раз)...")
        _whisper_model = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8")
    segments, _ = _whisper_model.transcribe(path, language="uk", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


async def transcribe_openai(path: str) -> str:
    """Розпізнає мову через OpenAI (точніше, але платно)."""
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=OPENAI_KEY)
    with open(path, "rb") as f:
        result = await client.audio.transcriptions.create(
            model="whisper-1", file=f, language="uk"
        )
    return result.text.strip()


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)

    voice = update.message.voice or update.message.audio
    file = await voice.get_file()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice.ogg")
        await file.download_to_drive(path)
        try:
            if OPENAI_KEY:
                text = await transcribe_openai(path)
            else:
                text = await asyncio.to_thread(transcribe_local, path)
        except Exception:
            log.exception("Не вдалося розпізнати голосове")
            text = ""

    if not text:
        await send(update, "Ой, я не розчула 🦉 Скажи ще раз трошки голосніше або напиши, будь ласка.")
        return

    await send(update, f"🎙 Я почула: «{text}»")
    await reply(update, context, f"(голосове) {text}")


async def setup_bot(app: Application) -> None:
    """Меню команд (кнопка «Меню» біля поля вводу) і опис бота."""
    await app.bot.set_my_commands([
        BotCommand("start", "Почати спочатку"),
        BotCommand("new", "Нове завдання"),
        BotCommand("report", "Звіт для батьків"),
        BotCommand("help", "Як це працює"),
    ])
    await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    await app.bot.set_my_short_description(
        "Допомагаю з домашкою 1–4 класу. Не даю відповідь, а розв'язую разом з тобою 🦉"
    )
    await app.bot.set_my_description(
        "Привіт! Я Сова Соня 🦉\n\n"
        "Допомагаю дітям 1–4 класу з домашкою: математика, українська мова, читання, "
        "«Я досліджую світ». Не роблю завдання замість дитини, а веду крок за кроком, "
        "щоб вона сама зрозуміла.\n\nНатисни «Почати» і надішли завдання."
    )


def main() -> None:
    if not TELEGRAM_TOKEN or not (ANTHROPIC_KEY or GEMINI_KEY):
        raise SystemExit(
            "Не знайдено ключі. У файлі .env потрібен TELEGRAM_BOT_TOKEN "
            "і GEMINI_API_KEY (безкоштовно) або ANTHROPIC_API_KEY."
        )

    app = Application.builder().token(TELEGRAM_TOKEN).post_init(setup_bot).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("new", new_task))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    log.info("Сова Соня запущена, модель: %s (%s)", MODEL, PROVIDER)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
