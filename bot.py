"""Сова Соня — Telegram-бот і мініапка, що допомагають дітям 1–4 класу з домашкою.

Запуск: python bot.py (або подвійний клік на start.command).
Піднімає три речі: сервер мініапки, безкоштовний тунель Cloudflare (дає HTTPS-адресу) і самого бота.
"""

import asyncio
import base64
import datetime as dt
import os
import re
import shutil
import tempfile
from typing import Dict, List, Optional

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    MenuButtonCommands,
    MenuButtonWebApp,
    ReplyKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import brain
import server
from brain import log

PORT = int(os.getenv("PORT", "8787"))
REPORT_HOUR = int(os.getenv("REPORT_HOUR", "20"))  # о котрій годині (за Києвом) надсилати вечірній звіт
WEBAPP_URL: Optional[str] = None  # з'являється після запуску тунелю

BTN_APP = "🦉 Відкрити Сову"
BTN_NEW = "📝 Нове завдання в чаті"
BTN_HELP = "❓ Як це працює"

HELP_TEXT = (
    "Я Сова Соня 🦉 Допомагаю з домашкою для 1–4 класу.\n\n"
    "Найзручніше — у застосунку: натисни «🦉 Відкрити Сову». Там:\n"
    "• профілі для кожної дитини;\n"
    "• допомога з домашкою: фото, текст або голос — і розв'язуємо разом, крок за кроком;\n"
    "• тренажер з математики;\n"
    "• прогрес і звіт для батьків.\n\n"
    "Можна й тут у чаті: просто надішли завдання."
)


def keyboard() -> ReplyKeyboardMarkup:
    # Кнопка без вшитої адреси: адреса тунелю міняється після перезапуску,
    # тому на натискання бот щоразу надсилає свіжу кнопку відкриття.
    rows: List[List[KeyboardButton]] = [[KeyboardButton(BTN_APP)], [KeyboardButton(BTN_NEW), KeyboardButton(BTN_HELP)]]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True,
                               input_field_placeholder="Відкрий Сову або напиши завдання")


# ---------- Чат-версія (запасний варіант) ----------

histories: Dict[int, List[dict]] = {}


async def ask_sova(chat_id: int, content) -> str:
    history = histories.setdefault(chat_id, [])
    history.append({"role": "user", "content": content})
    history[:] = brain.trim(history)
    try:
        answer = await brain.call_model(history)
    except Exception:
        log.exception("Помилка моделі (%s)", brain.PROVIDER)
        history.pop()
        return "Ой, у мене щось зламалось 🦉 Спробуй, будь ласка, ще раз за хвилинку."
    answer = answer or "Хм, давай ще раз. Напиши, будь ласка, що в тебе в завданні?"
    history.append({"role": "assistant", "content": answer})
    return answer


async def reply(update: Update, context: ContextTypes.DEFAULT_TYPE, content) -> None:
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    answer = await ask_sova(update.effective_chat.id, content)
    await update.message.reply_text(answer, reply_markup=keyboard())


async def send(update: Update, text: str) -> None:
    await update.message.reply_text(text, reply_markup=keyboard())


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    histories.pop(update.effective_chat.id, None)
    await send(update, "Привіт! Я Сова Соня 🦉 Допомагаю з домашкою для 1–4 класу.")
    if WEBAPP_URL:
        await update.message.reply_text(
            "Відкривай застосунок — там профілі дітей, допомога з домашкою, тренажер і звіт для батьків 👇",
            reply_markup=open_button(),
        )
    else:
        await send(update, "Застосунок зараз недоступний, але можна працювати тут: надішли завдання.")


async def new_task(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    histories.pop(update.effective_chat.id, None)
    await send(update, "Добре, почнімо нове завдання! Напиши його, сфотографуй або скажи голосом 🦉")


def open_button() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(BTN_APP, web_app=WebAppInfo(url=WEBAPP_URL))]])


async def open_app(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if WEBAPP_URL:
        await update.message.reply_text("Тисни, щоб відкрити Сову 👇", reply_markup=open_button())
    else:
        await send(update, "Застосунок зараз недоступний, але можна працювати тут: надішли завдання.")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await send(update, HELP_TEXT)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text.strip()
    if text == BTN_APP:
        return await open_app(update, context)
    if text == BTN_NEW:
        return await new_task(update, context)
    if text == BTN_HELP:
        return await help_cmd(update, context)
    await reply(update, context, text)


async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    file = await update.message.photo[-1].get_file()
    data = await file.download_as_bytearray()
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                     "data": base64.standard_b64encode(bytes(data)).decode("ascii")}},
        {"type": "text", "text": update.message.caption or "Ось моє завдання."},
    ]
    await reply(update, context, content)
    for msg in histories.get(update.effective_chat.id, []):
        if msg["content"] is content:
            msg["content"] = "(Дитина надіслала фото завдання.) " + content[1]["text"]


async def on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    file = await (update.message.voice or update.message.audio).get_file()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice.ogg")
        await file.download_to_drive(path)
        text = await brain.transcribe(path)
    if not text:
        await send(update, "Ой, я не розчула 🦉 Скажи ще раз трошки голосніше або напиши, будь ласка.")
        return
    await send(update, f"🎙 Я почула: «{text}»")
    await reply(update, context, f"(голосове) {text}")


async def on_webapp_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Застосунок, відкритий кнопкою під полем вводу, може надіслати короткий результат."""
    await send(update, "Чудово позаймались! 🌟 Прогрес збережено у застосунку.")


# ---------- Вечірній звіт ----------

def kyiv_now() -> dt.datetime:
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Kyiv"))
    except Exception:
        return dt.datetime.now()


async def send_evening_report(app: Application, user_id: int, day: Optional[dt.date] = None) -> bool:
    text = server.evening_report(user_id, day)
    if not text:
        return False
    markup = None
    if WEBAPP_URL:
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(
            "📊 Відкрити повний звіт", web_app=WebAppInfo(url=WEBAPP_URL + "#parents"))]])
    try:
        await app.bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup,
                                   disable_web_page_preview=True)
        return True
    except Exception:
        log.exception("Не вдалося надіслати вечірній звіт користувачу %s", user_id)
        return False


async def report_scheduler(app: Application) -> None:
    """Раз на хвилину перевіряє, чи настав час вечірнього звіту."""
    while True:
        try:
            now = kyiv_now()
            if REPORT_HOUR <= now.hour < 23:
                day = now.date()
                for uid in server.users_due_for_report(day):
                    if server.evening_report(uid, day) is None:
                        continue  # сьогодні не займались — нічого не надсилаємо
                    if await send_evening_report(app, uid, day):
                        server.mark_report_sent(uid, day)
                        log.info("Вечірній звіт надіслано користувачу %s", uid)
                    await asyncio.sleep(0.2)
        except Exception:
            log.exception("Помилка в розкладі вечірніх звітів")
        await asyncio.sleep(60)


# ---------- Тунель Cloudflare ----------

_tunnel_proc: Optional[asyncio.subprocess.Process] = None


async def start_tunnel(port: int) -> Optional[str]:
    """Запускає безкоштовний тунель Cloudflare і повертає HTTPS-адресу мініапки."""
    global _tunnel_proc
    binary = str(brain.BASE_DIR / "bin" / "cloudflared")
    if not os.path.exists(binary):
        binary = shutil.which("cloudflared") or ""
    if not binary:
        log.warning("cloudflared не знайдено — мініапка буде недоступна, працює лише чат.")
        return None

    _tunnel_proc = await asyncio.create_subprocess_exec(
        binary, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    pattern = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
    url = None

    async def read_until_url():
        nonlocal url
        while True:
            line = await _tunnel_proc.stdout.readline()
            if not line:
                return
            found = pattern.search(line.decode(errors="ignore"))
            if found:
                url = found.group(0)
                return

    try:
        await asyncio.wait_for(read_until_url(), timeout=45)
    except asyncio.TimeoutError:
        pass
    if not url:
        log.warning("Тунель не дав адресу — мініапка недоступна, працює лише чат.")
        return None

    async def drain():  # читаємо решту виводу, щоб тунель не зависав
        while _tunnel_proc and await _tunnel_proc.stdout.readline():
            pass

    asyncio.get_running_loop().create_task(drain())
    await wait_until_reachable(url)
    return url


async def wait_until_reachable(url: str, timeout: int = 90) -> None:
    """Нова адреса тунелю з'являється в інтернеті не миттєво — чекаємо, поки вона відкриється."""
    import httpx

    log.info("Чекаю, поки адреса мініапки стане доступною…")
    deadline = asyncio.get_running_loop().time() + timeout
    ok_in_row = 0
    async with httpx.AsyncClient(timeout=10) as client:
        while asyncio.get_running_loop().time() < deadline:
            try:
                r = await client.get(url + "/owl.svg")
                ok_in_row = ok_in_row + 1 if r.status_code == 200 else 0
            except Exception:
                ok_in_row = 0
            if ok_in_row >= 2:
                log.info("Адреса мініапки працює ✅")
                return
            await asyncio.sleep(3)
    log.warning("Адреса мініапки поки не відповідає — спробуй відкрити Сову за хвилинку.")


# ---------- Налаштування бота ----------

async def setup_bot(app: Application) -> None:
    await app.bot.set_my_commands([
        BotCommand("start", "Почати / відкрити Сову"),
        BotCommand("new", "Нове завдання в чаті"),
        BotCommand("help", "Як це працює"),
    ])
    if WEBAPP_URL:
        await app.bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Сова 🦉", web_app=WebAppInfo(url=WEBAPP_URL)))
    else:
        await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    await app.bot.set_my_short_description(
        "Допомагаю з домашкою 1–4 класу. Не даю відповідь, а розв'язую разом з дитиною 🦉")
    await app.bot.set_my_description(
        "Привіт! Я Сова Соня 🦉\n\n"
        "Допомагаю дітям 1–4 класу з домашкою: математика, українська мова, читання, "
        "«Я досліджую світ». Не роблю завдання замість дитини, а веду крок за кроком.\n\n"
        "У застосунку: профілі дітей, тренажер і звіт для батьків. Натисни «Почати».")


async def run() -> None:
    global WEBAPP_URL
    runner = await server.start_server(PORT)
    if brain.PROVIDER == "groq":
        await brain.groq_model()
    WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip() or await start_tunnel(PORT)

    app = Application.builder().token(brain.TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("new", new_task))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, on_webapp_data))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    try:
        async with app:
            await setup_bot(app)
            await app.start()
            await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)

            async def send_now(user_id: int) -> bool:
                return await send_evening_report(app, user_id)
            server.REPORT_SENDER = send_now
            scheduler = asyncio.get_running_loop().create_task(report_scheduler(app))
            log.info("Вечірній звіт батькам: щодня о %s:00 за Києвом", REPORT_HOUR)
            log.info("Сова Соня запущена, модель: %s (%s)", brain.MODEL, brain.PROVIDER)
            if WEBAPP_URL:
                log.info("Мініапка: %s (кнопка «Сова 🦉» у боті вже веде сюди)", WEBAPP_URL)
            try:
                await asyncio.Event().wait()
            finally:
                scheduler.cancel()
                await app.updater.stop()
                await app.stop()
    finally:
        await runner.cleanup()
        if _tunnel_proc and _tunnel_proc.returncode is None:
            _tunnel_proc.terminate()


def main() -> None:
    if not brain.TELEGRAM_TOKEN or not (brain.ANTHROPIC_KEY or brain.GEMINI_KEY):
        raise SystemExit("Не знайдено ключі. У файлі .env потрібен TELEGRAM_BOT_TOKEN "
                         "і GEMINI_API_KEY (безкоштовно) або ANTHROPIC_API_KEY.")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("Сову зупинено. Бувай! 🦉")


if __name__ == "__main__":
    main()
