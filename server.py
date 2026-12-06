"""Сервер мініапки Сови: віддає інтерфейс і API (профілі дітей, домашка з Совою, тренажер, звіти).

Дані зберігаються локально у файлі data.db поруч із ботом.
Кожен запит перевіряється підписом Telegram (initData), тож чужі люди не бачать даних.
"""

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import sqlite3
import tempfile
import time
from typing import Dict, List, Optional
from urllib.parse import parse_qsl

from aiohttp import web

import brain
from brain import log

WEBAPP_DIR = brain.BASE_DIR / "webapp"
DB_PATH = brain.BASE_DIR / "data.db"
DEV_MODE = os.getenv("SOVA_DEV", "") == "1"
APP_PROMPT = (brain.BASE_DIR / "prompt_app.md").read_text(encoding="utf-8")  # лише для перевірки поза Telegram

AVATARS = ["🦊", "🐼", "🐰", "🐯", "🐸", "🦄", "🐻", "🐱", "🐶", "🐨"]

# Фото поточних задач тримаємо лише в пам'яті (не на диску): session_id -> блок картинки
_session_images: Dict[int, dict] = {}


# ---------- База ----------

def db() -> sqlite3.Connection:
    if not hasattr(db, "conn"):
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, first_name TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS children (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, grade INTEGER,
            avatar TEXT, created TEXT, deleted INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, child_id INTEGER, title TEXT, status TEXT,
            created TEXT, finished TEXT, summary TEXT);
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, role TEXT, text TEXT,
            has_image INTEGER DEFAULT 0, created TEXT);
        CREATE TABLE IF NOT EXISTS practice (
            id INTEGER PRIMARY KEY AUTOINCREMENT, child_id INTEGER, session_id INTEGER, topic TEXT,
            question TEXT, answer TEXT, hint TEXT, done INTEGER DEFAULT 0, correct INTEGER DEFAULT 0,
            created TEXT, solved TEXT);
        CREATE TABLE IF NOT EXISTS drills (
            id INTEGER PRIMARY KEY AUTOINCREMENT, child_id INTEGER, mode TEXT, grade INTEGER,
            total INTEGER, first_try INTEGER, mistakes TEXT, stars INTEGER, created TEXT);
        """)
        ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
        pcols = {r[1] for r in conn.execute("PRAGMA table_info(practice)")}
        if "solved" not in pcols:
            conn.execute("ALTER TABLE practice ADD COLUMN solved TEXT")
        if "onboarded" not in ucols:
            conn.execute("ALTER TABLE users ADD COLUMN onboarded INTEGER DEFAULT 0")
        if "report_enabled" not in ucols:
            conn.execute("ALTER TABLE users ADD COLUMN report_enabled INTEGER DEFAULT 1")
        if "last_report" not in ucols:
            conn.execute("ALTER TABLE users ADD COLUMN last_report TEXT")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(children)")}
        if "profile" not in cols:
            conn.execute("ALTER TABLE children ADD COLUMN profile TEXT")
        if "notes" not in cols:
            conn.execute("ALTER TABLE children ADD COLUMN notes TEXT")
        conn.commit()
        db.conn = conn
    return db.conn


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def today() -> dt.date:
    return dt.date.today()


# ---------- Перевірка Telegram ----------

def check_init_data(init_data: str, max_age: int = 7 * 24 * 3600) -> Optional[dict]:
    """Перевіряє підпис initData від Telegram. Повертає користувача або None."""
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", "")
        check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", brain.TELEGRAM_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, received_hash):
            return None
        if time.time() - int(pairs.get("auth_date", "0")) > max_age:
            return None
        return json.loads(pairs.get("user", "{}"))
    except Exception:
        return None


@web.middleware
async def auth_middleware(request: web.Request, handler):
    if not request.path.startswith("/api/"):
        return await handler(request)
    user = check_init_data(request.headers.get("X-Init-Data", ""))
    if user is None and DEV_MODE:
        user = {"id": 1, "first_name": "Тест"}
    if not user or "id" not in user:
        return web.json_response({"error": "Відкрий застосунок через бота в Telegram."}, status=401)
    request["user"] = user
    conn = db()
    conn.execute("INSERT OR IGNORE INTO users (id, first_name, created) VALUES (?,?,?)",
                 (user["id"], user.get("first_name", ""), now()))
    conn.commit()
    return await handler(request)


@web.middleware
async def nocache_middleware(request: web.Request, handler):
    resp = await handler(request)
    if not request.path.startswith("/api/"):
        # no-cache = браузер щоразу коротко перевіряє, чи файл не змінився (304), тож оновлення видно одразу
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def own_child(request: web.Request, child_id) -> sqlite3.Row:
    row = db().execute(
        "SELECT * FROM children WHERE id=? AND user_id=? AND deleted=0",
        (int(child_id), request["user"]["id"]),
    ).fetchone()
    if not row:
        raise web.HTTPNotFound(text=json.dumps({"error": "Дитину не знайдено"}), content_type="application/json")
    return row


def own_session(request: web.Request, sid) -> sqlite3.Row:
    row = db().execute(
        "SELECT s.* FROM sessions s JOIN children c ON c.id=s.child_id "
        "WHERE s.id=? AND c.user_id=? AND c.deleted=0",
        (int(sid), request["user"]["id"]),
    ).fetchone()
    if not row:
        raise web.HTTPNotFound(text=json.dumps({"error": "Сесію не знайдено"}), content_type="application/json")
    return row


# ---------- Статистика ----------

def activity_days(child_id: int) -> List[dt.date]:
    conn = db()
    rows = conn.execute(
        "SELECT substr(created,1,10) d FROM drills WHERE child_id=? "
        "UNION SELECT substr(m.created,1,10) FROM messages m JOIN sessions s ON s.id=m.session_id "
        "WHERE s.child_id=? AND m.role='user' "
        "UNION SELECT substr(created,1,10) FROM practice WHERE child_id=? AND done=1",
        (child_id, child_id, child_id),
    ).fetchall()
    return sorted({dt.date.fromisoformat(r["d"]) for r in rows})


def streak(child_id: int) -> int:
    days = set(activity_days(child_id))
    d = today()
    if d not in days:
        d -= dt.timedelta(days=1)
    count = 0
    while d in days:
        count += 1
        d -= dt.timedelta(days=1)
    return count


def stars(child_id: int) -> int:
    conn = db()
    drill = conn.execute("SELECT COALESCE(SUM(stars),0) FROM drills WHERE child_id=?", (child_id,)).fetchone()[0]
    hw = conn.execute("SELECT COUNT(*) FROM sessions WHERE child_id=? AND status='done'", (child_id,)).fetchone()[0]
    pr = conn.execute("SELECT COUNT(*) FROM practice WHERE child_id=? AND correct=1", (child_id,)).fetchone()[0]
    return int(drill) + 3 * int(hw) + int(pr)


def child_json(row: sqlite3.Row) -> dict:
    pending = db().execute("SELECT COUNT(*) FROM practice WHERE child_id=? AND done=0", (row["id"],)).fetchone()[0]
    return {
        "id": row["id"], "name": row["name"], "grade": row["grade"], "avatar": row["avatar"],
        "stars": stars(row["id"]), "streak": streak(row["id"]),
        "profile": json.loads(row["profile"]) if row["profile"] else None,
        "practice_pending": pending,
    }


# ---------- API: профілі ----------

async def get_state(request: web.Request) -> web.Response:
    rows = db().execute(
        "SELECT * FROM children WHERE user_id=? AND deleted=0 ORDER BY id", (request["user"]["id"],)
    ).fetchall()
    urow = db().execute("SELECT onboarded, report_enabled FROM users WHERE id=?", (request["user"]["id"],)).fetchone()
    return web.json_response({
        "user": {"first_name": request["user"].get("first_name", ""), "onboarded": bool(urow and urow["onboarded"]),
                 "report_enabled": bool(urow["report_enabled"]) if urow else True},
        "children": [child_json(r) for r in rows],
        "avatars": AVATARS,
    })


async def mark_onboarded(request: web.Request) -> web.Response:
    conn = db()
    conn.execute("UPDATE users SET onboarded=1 WHERE id=?", (request["user"]["id"],))
    conn.commit()
    return web.json_response({"ok": True})


def clean_child(data: dict) -> dict:
    name = str(data.get("name", "")).strip()[:30]
    grade = int(data.get("grade", 1))
    avatar = data.get("avatar") if data.get("avatar") in AVATARS else AVATARS[0]
    if not name:
        raise web.HTTPBadRequest(text=json.dumps({"error": "Вкажи ім'я"}), content_type="application/json")
    if grade not in (1, 2, 3, 4):
        raise web.HTTPBadRequest(text=json.dumps({"error": "Клас має бути від 1 до 4"}), content_type="application/json")
    return {"name": name, "grade": grade, "avatar": avatar}


async def add_child(request: web.Request) -> web.Response:
    c = clean_child(await request.json())
    conn = db()
    count = conn.execute("SELECT COUNT(*) FROM children WHERE user_id=? AND deleted=0",
                         (request["user"]["id"],)).fetchone()[0]
    if count >= 8:
        return web.json_response({"error": "Можна додати до 8 дітей"}, status=400)
    cur = conn.execute(
        "INSERT INTO children (user_id, name, grade, avatar, created) VALUES (?,?,?,?,?)",
        (request["user"]["id"], c["name"], c["grade"], c["avatar"], now()),
    )
    conn.commit()
    return web.json_response(child_json(own_child(request, cur.lastrowid)))


async def edit_child(request: web.Request) -> web.Response:
    own_child(request, request.match_info["cid"])
    c = clean_child(await request.json())
    conn = db()
    conn.execute("UPDATE children SET name=?, grade=?, avatar=? WHERE id=?",
                 (c["name"], c["grade"], c["avatar"], int(request.match_info["cid"])))
    conn.commit()
    return web.json_response(child_json(own_child(request, request.match_info["cid"])))


async def delete_child(request: web.Request) -> web.Response:
    own_child(request, request.match_info["cid"])
    conn = db()
    conn.execute("UPDATE children SET deleted=1 WHERE id=?", (int(request.match_info["cid"]),))
    conn.commit()
    return web.json_response({"ok": True})


PROFILE_KEYS = {"likes", "favorite_game", "learn_style", "theme"}


async def save_profile(request: web.Request) -> web.Response:
    child = own_child(request, request.match_info["cid"])
    data = await request.json()
    profile = {}
    for k in PROFILE_KEYS:
        v = data.get(k)
        if isinstance(v, list):
            profile[k] = [str(x)[:40] for x in v][:8]
        elif v is not None:
            profile[k] = str(v)[:80]
    conn = db()
    conn.execute("UPDATE children SET profile=? WHERE id=?", (json.dumps(profile, ensure_ascii=False), child["id"]))
    conn.commit()
    return web.json_response(child_json(own_child(request, child["id"])))


async def child_home(request: web.Request) -> web.Response:
    child = own_child(request, request.match_info["cid"])
    conn = db()
    recent = []
    for s in conn.execute("SELECT * FROM sessions WHERE child_id=? ORDER BY id DESC LIMIT 4", (child["id"],)):
        recent.append({"kind": "homework", "id": s["id"], "title": s["title"] or "Домашка",
                       "status": s["status"], "date": s["created"]})
    for d in conn.execute("SELECT * FROM drills WHERE child_id=? ORDER BY id DESC LIMIT 4", (child["id"],)):
        recent.append({"kind": "drill", "mode": d["mode"], "title": DRILL_NAMES.get(d["mode"], d["mode"]),
                       "first_try": d["first_try"], "total": d["total"], "date": d["created"]})
    recent.sort(key=lambda r: r["date"], reverse=True)
    open_s = conn.execute("SELECT id, title FROM sessions WHERE child_id=? AND status='open' ORDER BY id DESC LIMIT 1",
                          (child["id"],)).fetchone()
    return web.json_response({
        "child": child_json(child),
        "recent": recent[:5],
        "open_session": dict(open_s) if open_s else None,
    })


# ---------- API: домашка з Совою ----------

def child_context(child: sqlite3.Row) -> str:
    """Коротко про дитину (йде ПІСЛЯ незмінної інструкції, щоб та кешувалась)."""
    p = json.loads(child["profile"]) if child["profile"] else {}
    lines = [f"CHILD: {child['name']}, grade {child['grade']}. Use the name sometimes, not every message."]
    if p.get("likes"):
        lines.append("Likes: " + ", ".join(p["likes"]))
    if p.get("favorite_game"):
        lines.append("Favourite game/cartoon/book: " + p["favorite_game"])
    if p.get("learn_style"):
        lines.append("Understands best: " + p["learn_style"])
    notes = (child["notes"] or "").strip()
    if notes:
        lines.append("What helped before:\n" + "\n".join(notes.split("\n")[-4:]))
    return "\n".join(lines)


def session_history(sid: int) -> List[dict]:
    rows = db().execute("SELECT role, text, has_image FROM messages WHERE session_id=? ORDER BY id", (sid,)).fetchall()
    history = [{"role": r["role"], "content": r["text"]} for r in rows]
    image = _session_images.get(sid)
    # Фото «важке» для лімітів: після кількох кроків Сова вже переказала задачу текстом
    if image and history and len(history) <= 3:
        history[0]["content"] = [image, {"type": "text", "text": history[0]["content"]}]
    if len(history) > 10:
        # Пам'ять: умова задачі (+ переказ Сови) і останні 8 повідомлень
        history = history[:2] + brain.trim(history[2:], max_len=8)
    return history


def image_block(data: dict) -> Optional[dict]:
    raw = data.get("image")
    if not raw:
        return None
    if "," in raw[:100]:
        raw = raw.split(",", 1)[1]
    if len(raw) > 8_000_000:
        raise web.HTTPBadRequest(text=json.dumps({"error": "Фото завелике"}), content_type="application/json")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": raw}}


async def sova_reply(sid: int, child: sqlite3.Row) -> str:
    try:
        answer = await brain.call_model(session_history(sid), extra_system=child_context(child), system=APP_PROMPT)
    except Exception:
        log.exception("Помилка моделі (%s)", brain.PROVIDER)
        raise web.HTTPServiceUnavailable(
            text=json.dumps({"error": "Сова на хвилинку задрімала 🦉 Спробуй ще раз."}),
            content_type="application/json")
    return answer or "Хм, давай ще раз. Що в тебе в завданні?"


async def homework_start(request: web.Request) -> web.Response:
    data = await request.json()
    child = own_child(request, data.get("child_id"))
    text = str(data.get("text", "")).strip()[:2000]
    image = image_block(data)
    if not text and not image:
        return web.json_response({"error": "Надішли завдання: фото, текст або голос"}, status=400)
    conn = db()
    conn.execute("UPDATE sessions SET status='done', finished=? WHERE child_id=? AND status='open'",
                 (now(), child["id"]))
    cur = conn.execute("INSERT INTO sessions (child_id, title, status, created) VALUES (?,?,?,?)",
                       (child["id"], "", "open", now()))
    sid = cur.lastrowid
    first_text = text or "Ось моє завдання на фото."
    conn.execute("INSERT INTO messages (session_id, role, text, has_image, created) VALUES (?,?,?,?,?)",
                 (sid, "user", first_text, 1 if image else 0, now()))
    conn.commit()
    if image:
        _session_images[sid] = image
    answer = await sova_reply(sid, child)
    conn.execute("INSERT INTO messages (session_id, role, text, created) VALUES (?,?,?,?)",
                 (sid, "assistant", answer, now()))
    conn.commit()
    return web.json_response({"session_id": sid, "reply": answer})


async def homework_say(request: web.Request) -> web.Response:
    s = own_session(request, request.match_info["sid"])
    child = own_child(request, s["child_id"])
    data = await request.json()
    text = str(data.get("text", "")).strip()[:2000]
    if not text:
        return web.json_response({"error": "Порожня відповідь"}, status=400)
    conn = db()
    conn.execute("INSERT INTO messages (session_id, role, text, created) VALUES (?,?,?,?)",
                 (s["id"], "user", text, now()))
    conn.commit()
    try:
        answer = await sova_reply(s["id"], child)
    except web.HTTPException:
        conn.execute("DELETE FROM messages WHERE id=(SELECT MAX(id) FROM messages WHERE session_id=?)", (s["id"],))
        conn.commit()
        raise
    conn.execute("INSERT INTO messages (session_id, role, text, created) VALUES (?,?,?,?)",
                 (s["id"], "assistant", answer, now()))
    conn.commit()
    return web.json_response({"reply": answer})


async def homework_get(request: web.Request) -> web.Response:
    s = own_session(request, request.match_info["sid"])
    rows = db().execute("SELECT role, text, has_image FROM messages WHERE session_id=? ORDER BY id", (s["id"],)).fetchall()
    return web.json_response({
        "id": s["id"], "status": s["status"], "title": s["title"],
        "messages": [{"role": r["role"], "text": r["text"], "has_image": bool(r["has_image"])} for r in rows],
    })


SUMMARY_SYSTEM = (
    "Ти аналізуєш, як дитина 1–4 класу робила домашку з помічником. "
    "Відповідай лише JSON без пояснень:\n"
    '{"title": "...", "topic": "...", "summary": "...", "helped": "...", '
    '"practice": [{"q": "...", "a": "...", "hint": "..."}]}\n'
    "title — 2–5 слів, яке було завдання (напр. «Задача на віднімання»).\n"
    "topic — тема для тренування (напр. «віднімання в межах 20», «правопис ненаголошених е, и»).\n"
    "summary — 1–2 короткі речення для батьків простою мовою: що вийшло само, де були труднощі.\n"
    "helped — одне коротке речення, що саме допомогло цій дитині зрозуміти (малюнок, приклад з життя, "
    "розбір на кроки тощо); порожньо, якщо незрозуміло.\n"
    "practice — рівно 3 нові схожі завдання на ту саму тему, трохи різні за складністю, для того самого класу. "
    "a — коротка правильна відповідь (число або 1–3 слова), яку дитина введе з клавіатури; "
    "hint — навідна підказка без відповіді. Обов'язково перевір кожну відповідь двічі.\n"
    "Без оцінок характеру дитини."
)


async def homework_finish(request: web.Request) -> web.Response:
    s = own_session(request, request.match_info["sid"])
    rows = db().execute("SELECT role, text FROM messages WHERE session_id=? ORDER BY id", (s["id"],)).fetchall()
    transcript = "\n".join(("Дитина: " if r["role"] == "user" else "Помічник: ") + r["text"] for r in rows)
    child = own_child(request, s["child_id"])
    title, summary, topic, helped, practice = "Домашка", "", "", "", []
    try:
        raw = await brain.call_model(
            [{"role": "user", "content": f"Клас: {child['grade']}.\n" + transcript[-12000:]}],
            system=SUMMARY_SYSTEM)
        parsed = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        title = str(parsed.get("title") or title)[:60]
        summary = str(parsed.get("summary") or "")[:400]
        topic = str(parsed.get("topic") or "")[:80]
        helped = str(parsed.get("helped") or "")[:200]
        for t in (parsed.get("practice") or [])[:3]:
            q, a = str(t.get("q", "")).strip(), str(t.get("a", "")).strip()
            if q and a:
                practice.append((q[:400], a[:40], str(t.get("hint", ""))[:300]))
    except Exception:
        log.warning("Не вдалося зробити підсумок сесії %s", s["id"])
    conn = db()
    conn.execute("UPDATE sessions SET status='done', finished=?, title=?, summary=? WHERE id=?",
                 (now(), title, summary, s["id"]))
    for q, a, h in practice:
        conn.execute("INSERT INTO practice (child_id, session_id, topic, question, answer, hint, created) "
                     "VALUES (?,?,?,?,?,?,?)", (child["id"], s["id"], topic, q, a, h, now()))
    if helped:
        notes = [n for n in (child["notes"] or "").split("\n") if n.strip()]
        notes.append(f"- {helped}")
        conn.execute("UPDATE children SET notes=? WHERE id=?", ("\n".join(notes[-8:]), child["id"]))
    conn.commit()
    _session_images.pop(s["id"], None)
    return web.json_response({"ok": True, "title": title, "stars_added": 3, "practice_added": len(practice)})


# ---------- API: закріплення (задачі від Сови) ----------

def normalize(ans: str) -> str:
    a = ans.lower().strip().replace("’", "'").replace("ʼ", "'")
    a = re.sub(r"[\s.!]+$", "", a)
    a = re.sub(r"\s+", " ", a)
    a = a.replace(",", ".")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*[a-zа-яіїєґ.]*", a)
    return m.group(1) if m else a


async def practice_list(request: web.Request) -> web.Response:
    child = own_child(request, request.match_info["cid"])
    rows = db().execute("SELECT id, topic, question, hint FROM practice WHERE child_id=? AND done=0 ORDER BY id LIMIT 12",
                        (child["id"],)).fetchall()
    return web.json_response({"tasks": [dict(r) for r in rows]})


async def practice_check(request: web.Request) -> web.Response:
    row = db().execute(
        "SELECT p.* FROM practice p JOIN children c ON c.id=p.child_id WHERE p.id=? AND c.user_id=? AND c.deleted=0",
        (int(request.match_info["pid"]), request["user"]["id"]),
    ).fetchone()
    if not row:
        return web.json_response({"error": "Задачу не знайдено"}, status=404)
    data = await request.json()
    attempt = int(data.get("attempt", 1))
    ok = normalize(str(data.get("answer", ""))) == normalize(row["answer"])
    reveal = not ok and attempt >= 3
    if ok or reveal:
        conn = db()
        conn.execute("UPDATE practice SET done=1, correct=?, solved=? WHERE id=?",
                     (1 if ok and attempt == 1 else 0, now(), row["id"]))
        conn.commit()
    return web.json_response({
        "correct": ok,
        "hint": row["hint"] if (not ok and attempt == 2) else "",
        "answer": row["answer"] if reveal else "",
    })


async def voice(request: web.Request) -> web.Response:
    if not request.content_type.startswith("multipart/"):
        return web.json_response({"error": "Немає запису"}, status=400)
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "audio":
        return web.json_response({"error": "Немає запису"}, status=400)
    suffix = ".mp4" if "mp4" in (field.headers.get("Content-Type") or "") else ".webm"
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice" + suffix)
        size = 0
        with open(path, "wb") as f:
            while True:
                chunk = await field.read_chunk()
                if not chunk:
                    break
                size += len(chunk)
                if size > 10_000_000:
                    return web.json_response({"error": "Запис задовгий"}, status=400)
                f.write(chunk)
        text = await brain.transcribe(path)
    if not text:
        return web.json_response({"error": "Не розчула 🦉 Скажи ще раз трошки голосніше."}, status=422)
    return web.json_response({"text": text})


# ---------- API: тренажер ----------

DRILL_NAMES = {
    "addsub": "Додавання і віднімання",
    "missing": "Пропущене число",
    "mult": "Таблиця множення",
    "div": "Ділення",
}


async def drill_result(request: web.Request) -> web.Response:
    data = await request.json()
    child = own_child(request, data.get("child_id"))
    mode = data.get("mode")
    if mode not in DRILL_NAMES:
        return web.json_response({"error": "Невідомий режим"}, status=400)
    total = max(1, min(int(data.get("total", 10)), 50))
    first = max(0, min(int(data.get("first_try", 0)), total))
    mistakes = [str(m)[:20] for m in (data.get("mistakes") or [])][:20]
    earned = max(0, min(int(data.get("stars", 0)), total + 5))
    conn = db()
    conn.execute(
        "INSERT INTO drills (child_id, mode, grade, total, first_try, mistakes, stars, created) VALUES (?,?,?,?,?,?,?,?)",
        (child["id"], mode, child["grade"], total, first, json.dumps(mistakes, ensure_ascii=False), earned, now()),
    )
    conn.commit()
    return web.json_response({"ok": True, "child": child_json(child)})


# ---------- API: звіт для батьків ----------

def report_data(child: sqlite3.Row, days: int = 7) -> dict:
    conn = db()
    since = (today() - dt.timedelta(days=days - 1)).isoformat()
    active = set(activity_days(child["id"]))
    week = []
    for i in range(days - 1, -1, -1):
        d = today() - dt.timedelta(days=i)
        week.append({"date": d.isoformat(), "active": d in active})

    modes = {}
    for r in conn.execute(
        "SELECT mode, SUM(total) t, SUM(first_try) f, COUNT(*) n FROM drills WHERE child_id=? AND created>=? GROUP BY mode",
        (child["id"], since),
    ):
        modes[r["mode"]] = {"name": DRILL_NAMES.get(r["mode"], r["mode"]), "sessions": r["n"],
                            "accuracy": round(100 * (r["f"] or 0) / max(1, r["t"] or 1))}
    hard = {}
    for r in conn.execute("SELECT mistakes FROM drills WHERE child_id=? AND created>=?", (child["id"], since)):
        for m in json.loads(r["mistakes"] or "[]"):
            hard[m] = hard.get(m, 0) + 1
    homework = [
        {"id": s["id"], "title": s["title"] or "Домашка", "summary": s["summary"] or "",
         "date": s["created"], "status": s["status"]}
        for s in conn.execute(
            "SELECT * FROM sessions WHERE child_id=? AND created>=? ORDER BY id DESC LIMIT 20",
            (child["id"], since))
    ]
    pr = conn.execute("SELECT COUNT(*) n, COALESCE(SUM(correct),0) ok FROM practice WHERE child_id=? AND done=1 AND created>=?",
                      (child["id"], since)).fetchone()
    return {
        "child": child_json(child),
        "notes": child["notes"] or "",
        "practice": {"done": pr["n"], "correct": pr["ok"]},
        "week": week,
        "drills": modes,
        "hard_examples": sorted(hard, key=lambda k: -hard[k])[:6],
        "homework": homework,
    }


async def report(request: web.Request) -> web.Response:
    child = own_child(request, request.match_info["cid"])
    return web.json_response(report_data(child))


ADVICE_SYSTEM = (
    "Ти — Сова Соня, помічник з навчання для молодшої школи. Напиши батькам короткий підсумок тижня "
    "(3–5 речень, тепло і по-людськи, без жаргону): що дитина робила, що вдається, де варто допомогти, "
    "і одну конкретну просту пораду на наступний тиждень. Без оцінок характеру. Без заголовків і списків."
)


async def report_advice(request: web.Request) -> web.Response:
    child = own_child(request, request.match_info["cid"])
    data = report_data(child)
    facts = json.dumps({k: data[k] for k in ("drills", "hard_examples", "homework", "practice", "notes")}, ensure_ascii=False)
    prompt = f"Дитина: {child['name']}, {child['grade']} клас. Дні з заняттями: " \
             f"{sum(1 for d in data['week'] if d['active'])} з 7. Дані за тиждень: {facts}"
    try:
        text = await brain.call_model([{"role": "user", "content": prompt}], system=ADVICE_SYSTEM)
    except Exception:
        log.exception("Помилка підсумку для батьків")
        return web.json_response({"error": "Не вдалося зробити підсумок, спробуй пізніше."}, status=503)
    return web.json_response({"text": text})


# ---------- Вечірній звіт для батьків ----------

REPORT_SENDER = None  # бот підставляє сюди функцію надсилання (async, user_id -> bool)

MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
          "вересня", "жовтня", "листопада", "грудня"]


def _h(t) -> str:
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def child_day(child: sqlite3.Row, day: dt.date) -> Optional[str]:
    """Блок звіту про одну дитину за день (HTML для Telegram) або None, якщо занять не було."""
    conn = db()
    d = day.isoformat()
    sessions = conn.execute(
        "SELECT s.* FROM sessions s WHERE s.child_id=? AND EXISTS (SELECT 1 FROM messages m WHERE m.session_id=s.id "
        "AND m.role='user' AND substr(m.created,1,10)=?) ORDER BY s.id", (child["id"], d)).fetchall()
    drills = conn.execute("SELECT * FROM drills WHERE child_id=? AND substr(created,1,10)=? ORDER BY id",
                          (child["id"], d)).fetchall()
    # закріплення рахуємо за днем розв'язання
    pr = conn.execute("SELECT COUNT(*) n, COALESCE(SUM(correct),0) ok FROM practice WHERE child_id=? AND done=1 "
                      "AND substr(COALESCE(solved,''),1,10)=?", (child["id"], d)).fetchone()
    if not sessions and not drills and not pr["n"]:
        return None

    lines = [f"{_h(child['avatar'])} <b>{_h(child['name'])}</b> ({child['grade']} клас)"]
    if sessions:
        done = [x for x in sessions if x["status"] == "done"]
        lines.append(f"📚 Домашка: {len(done)} {_plural(len(done), 'задача', 'задачі', 'задач')}"
                     + (f", ще {len(sessions) - len(done)} не завершено" if len(sessions) > len(done) else ""))
        for x in done[:5]:
            summary = f" — {_h(x['summary'])}" if x["summary"] else ""
            lines.append(f"  • {_h(x['title'] or 'Задача')}{summary}")
    if pr["n"]:
        lines.append(f"🎯 Закріплення: {pr['ok']} з {pr['n']} правильно з першої спроби")
    hard = []
    for x in drills:
        lines.append(f"⚡ Тренажер, {_h(DRILL_NAMES.get(x['mode'], x['mode']).lower())}: "
                     f"{x['first_try']} з {x['total']} з першої спроби")
        hard += json.loads(x["mistakes"] or "[]")
    if hard:
        lines.append("🤔 Варто повторити: " + ", ".join(_h(h) for h in list(dict.fromkeys(hard))[:5]))
    st = streak(child["id"])
    lines.append(f"⭐ Усього зірок: {stars(child['id'])}" + (f" · 🔥 {st} {_plural(st, 'день', 'дні', 'днів')} поспіль" if st > 1 else ""))
    return "\n".join(lines)


def evening_report(user_id: int, day: Optional[dt.date] = None) -> Optional[str]:
    """Повний вечірній звіт для батьків або None, якщо сьогодні ніхто не займався."""
    day = day or today()
    kids = db().execute("SELECT * FROM children WHERE user_id=? AND deleted=0 ORDER BY id", (user_id,)).fetchall()
    blocks = [b for b in (child_day(c, day) for c in kids) if b]
    if not blocks:
        return None
    head = f"🦉 <b>Вечірній звіт · {day.day} {MONTHS[day.month - 1]}</b>"
    return head + "\n\n" + "\n\n".join(blocks)


def users_due_for_report(day: dt.date) -> List[int]:
    rows = db().execute(
        "SELECT id FROM users WHERE COALESCE(report_enabled,1)=1 AND COALESCE(last_report,'')<>?", (day.isoformat(),)
    ).fetchall()
    return [r["id"] for r in rows]


def mark_report_sent(user_id: int, day: dt.date) -> None:
    conn = db()
    conn.execute("UPDATE users SET last_report=? WHERE id=?", (day.isoformat(), user_id))
    conn.commit()


async def get_settings(request: web.Request) -> web.Response:
    row = db().execute("SELECT report_enabled FROM users WHERE id=?", (request["user"]["id"],)).fetchone()
    return web.json_response({"report_enabled": bool(row["report_enabled"]) if row else True})


async def put_settings(request: web.Request) -> web.Response:
    data = await request.json()
    conn = db()
    conn.execute("UPDATE users SET report_enabled=? WHERE id=?",
                 (1 if data.get("report_enabled") else 0, request["user"]["id"]))
    conn.commit()
    return await get_settings(request)


async def send_report_now(request: web.Request) -> web.Response:
    if evening_report(request["user"]["id"]) is None:
        return web.json_response({"error": "Сьогодні ще не було занять — звіту поки нема про що 🦉"}, status=400)
    if REPORT_SENDER is None:
        return web.json_response({"error": "Бот зараз не підключений"}, status=503)
    ok = await REPORT_SENDER(request["user"]["id"])
    if not ok:
        return web.json_response({"error": "Не вдалося надіслати. Напиши боту /start і спробуй ще раз."}, status=502)
    return web.json_response({"ok": True})


# ---------- Запуск ----------

async def index(request: web.Request) -> web.FileResponse:
    return web.FileResponse(WEBAPP_DIR / "index.html")


def make_app() -> web.Application:
    app = web.Application(middlewares=[nocache_middleware, auth_middleware], client_max_size=15 * 1024 * 1024)
    app.add_routes([
        web.get("/", index),
        web.get("/api/state", get_state),
        web.post("/api/onboarded", mark_onboarded),
        web.get("/api/settings", get_settings),
        web.put("/api/settings", put_settings),
        web.post("/api/report/send-now", send_report_now),
        web.post("/api/children", add_child),
        web.put("/api/children/{cid}", edit_child),
        web.delete("/api/children/{cid}", delete_child),
        web.get("/api/children/{cid}/home", child_home),
        web.put("/api/children/{cid}/profile", save_profile),
        web.get("/api/practice/{cid}", practice_list),
        web.post("/api/practice/check/{pid}", practice_check),
        web.post("/api/homework/start", homework_start),
        web.get("/api/homework/{sid}", homework_get),
        web.post("/api/homework/{sid}/say", homework_say),
        web.post("/api/homework/{sid}/finish", homework_finish),
        web.post("/api/voice", voice),
        web.post("/api/drills", drill_result),
        web.get("/api/report/{cid}", report),
        web.post("/api/report/{cid}/advice", report_advice),
    ])
    app.router.add_static("/", WEBAPP_DIR, show_index=False)
    return app


async def start_server(port: int) -> web.AppRunner:
    runner = web.AppRunner(make_app(), access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    log.info("Мініапка працює на http://127.0.0.1:%s", port)
    return runner


if __name__ == "__main__":
    # Окремий запуск для перевірки інтерфейсу поза Telegram: SOVA_DEV=1 python server.py
    web.run_app(make_app(), host="127.0.0.1", port=int(os.getenv("PORT", "8080")))
