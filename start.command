#!/bin/bash
# Подвійний клік у Finder — і бот запускається.
cd "$(dirname "$0")" || exit 1

if [ ! -d ".venv" ]; then
  echo "Перший запуск: ставлю все потрібне (пару хвилин)..."
  python3 -m venv .venv || { echo "Потрібен Python 3: https://www.python.org/downloads/"; read -r; exit 1; }
  ./.venv/bin/pip install -q --upgrade pip
  ./.venv/bin/pip install -q -r requirements.txt || { echo "Не вдалося встановити бібліотеки."; read -r; exit 1; }
fi

[ -f ".env" ] || cp .env.example .env

get_value() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
set_value() {
  python3 - "$1" "$2" <<'PY'
import sys, re, pathlib
key, val = sys.argv[1], sys.argv[2]
p = pathlib.Path(".env")
text = p.read_text(encoding="utf-8")
line = f"{key}={val}"
text = re.sub(rf"^{key}=.*$", line, text, flags=re.M) if re.search(rf"^{key}=", text, flags=re.M) else text + f"\n{line}\n"
p.write_text(text, encoding="utf-8")
PY
}

if [ -z "$(get_value TELEGRAM_BOT_TOKEN)" ]; then
  read -r -p "Встав токен бота від @BotFather і натисни Enter: " v
  set_value TELEGRAM_BOT_TOKEN "$v"
fi
if [ -z "$(get_value ANTHROPIC_API_KEY)" ] && [ -z "$(get_value GEMINI_API_KEY)" ]; then
  read -r -p "Встав безкоштовний ключ Gemini (aistudio.google.com → Get API key) і натисни Enter: " v
  set_value GEMINI_API_KEY "$v"
fi
chmod 600 .env

echo "Запускаю Сову Соню. Щоб зупинити — закрий це вікно або натисни Ctrl+C."
echo "Поки бот працює, Мак не засинатиме (але кришку MacBook не закривай)."
caffeinate -i ./.venv/bin/python bot.py
