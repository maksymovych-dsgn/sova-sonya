#!/bin/bash
# Подвійний клік у Finder — і бот запускається.
cd "$(dirname "$0")" || exit 1

if [ ! -d ".venv" ]; then
  echo "Перший запуск: ставлю все потрібне (пару хвилин)..."
  python3 -m venv .venv || { echo "Потрібен Python 3: https://www.python.org/downloads/"; read -r; exit 1; }
  ./.venv/bin/pip install -q --upgrade pip
fi
echo "Перевіряю бібліотеки..."
./.venv/bin/pip install -q -r requirements.txt || { echo "Не вдалося встановити бібліотеки."; read -r; exit 1; }

# Безкоштовний тунель Cloudflare: дає мініапці HTTPS-адресу (завантажується один раз з офіційного GitHub Cloudflare)
if [ ! -x "bin/cloudflared" ] && ! command -v cloudflared >/dev/null 2>&1; then
  echo "Завантажую Cloudflare Tunnel для мініапки (один раз)..."
  mkdir -p bin
  if [ "$(uname -m)" = "arm64" ]; then f="cloudflared-darwin-arm64.tgz"; else f="cloudflared-darwin-amd64.tgz"; fi
  curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/$f" | tar -xz -C bin \
    && chmod +x bin/cloudflared \
    || echo "Не вдалося завантажити тунель — бот працюватиме лише як чат."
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

# Токен бота має вигляд 1234567890:AAH... — якщо в .env щось інше, питаємо заново
token="$(get_value TELEGRAM_BOT_TOKEN)"
until [[ "$token" =~ ^[0-9]{6,}:[A-Za-z0-9_-]{30,}$ ]]; do
  [ -n "$token" ] && echo "Це не схоже на токен бота. Він має вигляд 1234567890:AAH... Спробуй ще раз."
  read -r -p "Встав токен бота від @BotFather і натисни Enter: " token
  token="$(echo "$token" | tr -d '[:space:]')"
done
set_value TELEGRAM_BOT_TOKEN "$token"

# Мозок Сови: безкоштовний ключ Groq (gsk_...) або Gemini старого формату (AIza...), якщо немає ключа Claude
if [ -z "$(get_value ANTHROPIC_API_KEY)" ]; then
  groq="$(get_value GROQ_API_KEY)"; gem="$(get_value GEMINI_API_KEY)"
  if ! [[ "$groq" =~ ^gsk_[A-Za-z0-9]{20,}$ ]] && ! [[ "$gem" =~ ^AIza[A-Za-z0-9_-]{30,}$ ]]; then
    while true; do
      read -r -p "Встав ключ Groq (gsk_...) або Gemini (AIza...) і натисни Enter: " key
      key="$(echo "$key" | tr -d '[:space:]')"
      if [[ "$key" =~ ^gsk_[A-Za-z0-9]{20,}$ ]]; then set_value GROQ_API_KEY "$key"; break; fi
      if [[ "$key" =~ ^AIza[A-Za-z0-9_-]{30,}$ ]]; then set_value GEMINI_API_KEY "$key"; break; fi
      echo "Це не схоже ні на ключ Groq (починається з gsk_), ні на ключ Gemini (починається з AIza). Спробуй ще раз."
    done
  fi
fi
chmod 600 .env

echo "Запускаю Сову Соню. Щоб зупинити — закрий це вікно або натисни Ctrl+C."
echo "Поки бот працює, Мак не засинатиме (але кришку MacBook не закривай)."
caffeinate -i ./.venv/bin/python bot.py
