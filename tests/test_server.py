"""Автотести сервера мініапки. Запуск: .venv/bin/python -m pytest tests -q"""
import asyncio, hashlib, hmac, json, os, sys, time, urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "123456:TESTTOKENabcdefghijklmnopqrstuvwxyz")
os.environ.setdefault("GROQ_API_KEY", "gsk_test")

import brain, server  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

FAKE_SUMMARY = json.dumps({
    "title": "Задача про блоки", "topic": "віднімання до 20", "summary": "Розв'язала сама.",
    "helped": "Малюнок з блоками.",
    "practice": [{"q": "15 − 6 = ?", "a": "9", "hint": "Відніми 5, потім 1"},
                 {"q": "У кошику 12 яблук, 5 з'їли. Скільки лишилось?", "a": "7 яблук", "hint": "12 − 5"},
                 {"q": "Як пишеться: м_л_ко?", "a": "молоко", "hint": "Перевір словником"}]}, ensure_ascii=False)


async def fake_model(history, extra_system="", system=None):
    fake_model.calls.append({"history": history, "extra": extra_system, "system": system})
    if system and "JSON" in system:
        return "```json\n" + FAKE_SUMMARY + "\n```"
    if system:
        return "Підсумок тижня для батьків."
    return "Що нам відомо? **7** блоків."
fake_model.calls = []


def init_data(uid=42, token=None, age=0):
    token = token or brain.TELEGRAM_TOKEN
    user = json.dumps({"id": uid, "first_name": "Ден"}, separators=(",", ":"))
    pairs = {"auth_date": str(int(time.time()) - age), "query_id": "q", "user": user, "signature": "s"}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(pairs)


@pytest.fixture
def client(tmp_path, monkeypatch):
    if hasattr(server.db, "conn"):
        del server.db.conn
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(server, "DEV_MODE", False)
    monkeypatch.setattr(brain, "call_model", fake_model)
    fake_model.calls.clear()
    loop = asyncio.new_event_loop()
    c = TestClient(TestServer(server.make_app()), loop=loop)
    loop.run_until_complete(c.start_server())
    yield c, loop
    loop.run_until_complete(c.close())
    loop.close()
    if hasattr(server.db, "conn"):
        del server.db.conn


def call(client, method, path, uid=42, **kw):
    c, loop = client
    headers = {"X-Init-Data": init_data(uid)}
    async def go():
        r = await getattr(c, method)(path, headers=headers, **kw)
        try:
            body = await r.json()
        except Exception:
            body = await r.text()
        return r.status, body
    return loop.run_until_complete(go())


def add_child(client, **kw):
    data = {"name": "Марійка", "grade": 2, "avatar": "🐼", **kw}
    return call(client, "post", "/api/children", json=data)


# ---------- Безпека ----------

def test_no_init_data_rejected(client):
    c, loop = client
    r = loop.run_until_complete(c.get("/api/state"))
    assert r.status == 401


def test_forged_and_expired_init_data_rejected(client):
    c, loop = client
    bad = init_data(token="999:OTHERBOT")
    old = init_data(age=8 * 24 * 3600)
    for d in (bad, old):
        r = loop.run_until_complete(c.get("/api/state", headers={"X-Init-Data": d}))
        assert r.status == 401


def test_other_parent_cannot_see_child(client):
    _, ch = add_child(client)
    for method, path in [("get", f"/api/report/{ch['id']}"), ("get", f"/api/children/{ch['id']}/home"),
                         ("delete", f"/api/children/{ch['id']}"), ("get", f"/api/practice/{ch['id']}")]:
        status, _ = call(client, method, path, uid=99)
        assert status == 404, path


def test_static_files_served_without_auth(client):
    c, loop = client
    for path in ["/", "/style.css", "/script.js", "/icons.svg", "/owl.svg"]:
        r = loop.run_until_complete(c.get(path))
        assert r.status == 200, path


# ---------- Профілі ----------

def test_child_validation(client):
    assert add_child(client, name="")[0] == 400
    assert add_child(client, grade=5)[0] == 400
    status, ch = add_child(client, avatar="💀")
    assert status == 200 and ch["avatar"] == server.AVATARS[0]


def test_child_limit(client):
    for i in range(8):
        assert add_child(client, name=f"Дитина {i}")[0] == 200
    assert add_child(client, name="Дев'ята")[0] == 400


def test_profile_feeds_sova_context(client):
    _, ch = add_child(client)
    status, saved = call(client, "put", f"/api/children/{ch['id']}/profile",
                         json={"likes": ["Ігри з кубиками й будуванням"], "favorite_game": "Майнкрафт",
                               "learn_style": "Коли показують малюнком", "theme": "blocks", "hack": "x"})
    assert status == 200 and "hack" not in saved["profile"]
    call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "7-3"})
    extra = fake_model.calls[-1]["extra"]
    assert "Майнкрафт" in extra and "малюнком" in extra and "grade 2" in extra
    # незмінна інструкція окремо від даних дитини (щоб кешувалась)
    assert "ASSOCIATIONS" in server.APP_PROMPT and "Майнкрафт" not in server.APP_PROMPT


def test_delete_child_hides_it(client):
    _, ch = add_child(client)
    assert call(client, "delete", f"/api/children/{ch['id']}")[0] == 200
    assert call(client, "get", "/api/state")[1]["children"] == []


# ---------- Домашка ----------

def test_homework_full_cycle(client):
    _, ch = add_child(client)
    assert call(client, "post", "/api/homework/start", json={"child_id": ch["id"]})[0] == 400
    status, hw = call(client, "post", "/api/homework/start",
                      json={"child_id": ch["id"], "text": "задача", "image": "data:image/jpeg;base64,AAAA"})
    assert status == 200 and hw["reply"]
    sid = hw["session_id"]
    # фото лишається для Сови в наступних кроках
    call(client, "post", f"/api/homework/{sid}/say", json={"text": "не знаю"})
    first = fake_model.calls[-1]["history"][0]["content"]
    assert isinstance(first, list) and first[0]["type"] == "image"
    assert call(client, "post", f"/api/homework/{sid}/say", json={"text": "  "})[0] == 400
    status, s = call(client, "get", f"/api/homework/{sid}")
    assert status == 200 and len(s["messages"]) == 4 and s["messages"][0]["has_image"]
    status, fin = call(client, "post", f"/api/homework/{sid}/finish", json={})
    assert fin["practice_added"] == 3 and fin["title"] == "Задача про блоки"
    home = call(client, "get", f"/api/children/{ch['id']}/home")[1]
    assert home["child"]["stars"] == 3 and home["child"]["practice_pending"] == 3
    # «що допомогло» запам'ятовується для наступних занять
    call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "нова"})
    assert "Малюнок з блоками" in fake_model.calls[-1]["extra"]


def test_new_homework_closes_previous(client):
    _, ch = add_child(client)
    a = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "1"})[1]
    call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "2"})
    assert call(client, "get", f"/api/homework/{a['session_id']}")[1]["status"] == "done"


def test_model_failure_returns_friendly_error(client, monkeypatch):
    _, ch = add_child(client)
    sid = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "x"})[1]["session_id"]
    async def broken(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(brain, "call_model", broken)
    status, body = call(client, "post", f"/api/homework/{sid}/say", json={"text": "привіт"})
    assert status == 503 and "Сова" in body["error"]
    # повідомлення дитини не лишилось «висіти» без відповіді
    assert len(call(client, "get", f"/api/homework/{sid}")[1]["messages"]) == 2


def test_broken_summary_json_still_finishes(client, monkeypatch):
    _, ch = add_child(client)
    sid = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "x"})[1]["session_id"]
    async def bad_json(history, extra_system="", system=None):
        return "вибач, не JSON"
    monkeypatch.setattr(brain, "call_model", bad_json)
    status, fin = call(client, "post", f"/api/homework/{sid}/finish", json={})
    assert status == 200 and fin["practice_added"] == 0


# ---------- Закріплення ----------

def test_practice_attempts_hint_and_reveal(client):
    _, ch = add_child(client)
    sid = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "x"})[1]["session_id"]
    call(client, "post", f"/api/homework/{sid}/finish", json={})
    tasks = call(client, "get", f"/api/practice/{ch['id']}")[1]["tasks"]
    assert len(tasks) == 3 and "answer" not in tasks[0]  # відповідь не віддається наперед
    t1, t2, t3 = tasks
    r = call(client, "post", f"/api/practice/check/{t1['id']}", json={"answer": "8", "attempt": 1})[1]
    assert r == {"correct": False, "hint": "", "answer": ""}
    r = call(client, "post", f"/api/practice/check/{t1['id']}", json={"answer": "8", "attempt": 2})[1]
    assert r["hint"] and not r["answer"]
    r = call(client, "post", f"/api/practice/check/{t1['id']}", json={"answer": "8", "attempt": 3})[1]
    assert r["answer"] == "9"
    assert call(client, "post", f"/api/practice/check/{t2['id']}", json={"answer": " 7 ", "attempt": 1})[1]["correct"]
    assert call(client, "post", f"/api/practice/check/{t3['id']}", json={"answer": "Молоко.", "attempt": 1})[1]["correct"]
    assert call(client, "get", f"/api/practice/{ch['id']}")[1]["tasks"] == []
    rep = call(client, "get", f"/api/report/{ch['id']}")[1]
    assert rep["practice"] == {"done": 3, "correct": 2}


@pytest.mark.parametrize("a,b,ok", [("5", "5 цукерок", True), ("3,5", "3.5", True), ("Молоко", "молоко!", True),
                                    ("м'ята", "м’ята", True), ("6", "5", False), ("", "0", False)])
def test_answer_normalization(a, b, ok):
    assert (server.normalize(a) == server.normalize(b)) is ok


# ---------- Тренажер і звіт ----------

def test_drill_and_report(client):
    _, ch = add_child(client)
    assert call(client, "post", "/api/drills", json={"child_id": ch["id"], "mode": "hack"})[0] == 400
    status, r = call(client, "post", "/api/drills", json={"child_id": ch["id"], "mode": "mult", "total": 10,
                                                          "first_try": 7, "mistakes": ["7×8", "6×9"], "stars": 999})
    assert status == 200 and r["child"]["stars"] <= 15  # зірки не накрутити
    rep = call(client, "get", f"/api/report/{ch['id']}")[1]
    assert rep["drills"]["mult"]["accuracy"] == 70 and "7×8" in rep["hard_examples"]
    assert sum(d["active"] for d in rep["week"]) == 1 and rep["child"]["streak"] == 1
    assert call(client, "post", f"/api/report/{ch['id']}/advice", json={})[1]["text"]


def test_voice_requires_audio(client):
    from aiohttp import FormData
    form = FormData()
    form.add_field("other", "x")
    status, _ = call(client, "post", "/api/voice", data=form)
    assert status == 400


def test_app_uses_short_prompt_and_drops_photo_later(client):
    _, ch = add_child(client)
    sid = call(client, "post", "/api/homework/start",
               json={"child_id": ch["id"], "text": "x", "image": "data:image/jpeg;base64,AAAA"})[1]["session_id"]
    assert fake_model.calls[-1]["system"] == server.APP_PROMPT and len(server.APP_PROMPT) < 4500
    for i in range(3):
        call(client, "post", f"/api/homework/{sid}/say", json={"text": f"крок {i}"})
    first = fake_model.calls[-1]["history"][0]["content"]
    assert isinstance(first, str)  # після кількох кроків фото вже не надсилається


def test_long_session_keeps_task_and_recent_only(client):
    _, ch = add_child(client)
    sid = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "УМОВА"})[1]["session_id"]
    for i in range(10):
        call(client, "post", f"/api/homework/{sid}/say", json={"text": f"крок {i}"})
    hist = fake_model.calls[-1]["history"]
    assert hist[0]["content"] == "УМОВА" and len(hist) <= 10 and hist[-1]["content"] == "крок 9"
    assert hist[2]["role"] == "user"


def test_onboarding_flag(client):
    assert call(client, "get", "/api/state")[1]["user"]["onboarded"] is False
    assert call(client, "post", "/api/onboarded", json={})[0] == 200
    assert call(client, "get", "/api/state")[1]["user"]["onboarded"] is True
    assert call(client, "get", "/api/state", uid=7)[1]["user"]["onboarded"] is False


def test_evening_report_content_and_silence(client):
    assert server.evening_report(42) is None  # немає дітей — немає звіту
    _, ch = add_child(client)
    assert server.evening_report(42) is None  # дитина є, але не займалась — мовчимо
    sid = call(client, "post", "/api/homework/start", json={"child_id": ch["id"], "text": "x"})[1]["session_id"]
    call(client, "post", f"/api/homework/{sid}/finish", json={})
    tasks = call(client, "get", f"/api/practice/{ch['id']}")[1]["tasks"]
    call(client, "post", f"/api/practice/check/{tasks[0]['id']}", json={"answer": "9", "attempt": 1})
    call(client, "post", "/api/drills", json={"child_id": ch["id"], "mode": "mult", "total": 10, "first_try": 8,
                                              "mistakes": ["7×8"], "stars": 8})
    text = server.evening_report(42)
    assert "Марійка" in text and "Задача про блоки" in text and "Розв'язала сама" in text
    assert "Закріплення: 1 з 1" in text and "8 з 10" in text and "7×8" in text
    assert server.evening_report(99) is None  # чужим батькам — нічого


def test_report_settings_and_schedule_bookkeeping(client):
    assert call(client, "get", "/api/settings")[1]["report_enabled"] is True
    import datetime as dt
    day = dt.date.today()
    assert 42 in server.users_due_for_report(day)
    server.mark_report_sent(42, day)
    assert 42 not in server.users_due_for_report(day)  # другий раз за день не шлемо
    call(client, "put", "/api/settings", json={"report_enabled": False})
    assert 42 not in server.users_due_for_report(day + dt.timedelta(days=1))  # вимкнено — не шлемо


def test_send_now_requires_activity_and_bot(client, monkeypatch):
    status, body = call(client, "post", "/api/report/send-now", json={})
    assert status == 400
    _, ch = add_child(client)
    call(client, "post", "/api/drills", json={"child_id": ch["id"], "mode": "addsub", "total": 10, "first_try": 9, "stars": 9})
    sent = []
    async def fake_sender(uid):
        sent.append(uid)
        return True
    monkeypatch.setattr(server, "REPORT_SENDER", fake_sender)
    assert call(client, "post", "/api/report/send-now", json={})[0] == 200 and sent == [42]
