"""Тести вибору моделі Groq і формату запитів."""
import asyncio, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "1:x")
os.environ.setdefault("GROQ_API_KEY", "gsk_x")
import brain  # noqa: E402

IMG = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAA"}},
       {"type": "text", "text": "Ось завдання"}]


class R:
    def __init__(self, code, body=None, text=None):
        self.status_code, self._b, self.text = code, body or {}, text or str(body)
    def json(self):
        return self._b


def run(models, responder):
    brain._groq_model = None
    brain._groq_no_vision = False
    calls = []
    class H:
        async def get(self, url, headers):
            return R(200, {"data": [{"id": m} for m in models]})
        async def post(self, url, json, headers):
            calls.append(dict(json))
            return responder(json, len(calls))
    brain._http = H()
    out = asyncio.run(brain._call_groq([{"role": "user", "content": IMG}], "system"))
    return out, calls


def ok(text="Відповідь"):
    return R(200, {"choices": [{"message": {"content": text}}]})


def test_picks_best_available_model():
    _, calls = run(["llama-3.3-70b-versatile", "qwen/qwen3.8-27b"], lambda j, n: ok())
    assert calls[0]["model"] == "qwen/qwen3.8-27b"


def test_falls_back_to_any_model():
    _, calls = run(["some/new-model"], lambda j, n: ok())
    assert calls[0]["model"] == "some/new-model"


def test_image_passed_as_data_url():
    _, calls = run(["qwen/qwen3.8-27b"], lambda j, n: ok())
    part = calls[0]["messages"][1]["content"][0]
    assert part["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_no_vision_model_degrades_gracefully():
    def resp(j, n):
        has_img = any(isinstance(m["content"], list) for m in j["messages"])
        return R(400, text='{"error":"image input not supported"}') if has_img else ok()
    out, calls = run(["openai/gpt-oss-120b"], resp)
    assert out == "Відповідь" and "переписати" in calls[-1]["messages"][1]["content"]


def test_reasoning_options_fallback_and_think_stripped():
    def resp(j, n):
        if "reasoning_effort" in j or "reasoning_format" in j:
            return R(400, text='{"error":"reasoning option is not supported"}')
        return ok("<think>роздуми</think>Що відомо?")
    out, calls = run(["qwen/qwen3.8-27b"], resp)
    assert out == "Що відомо?" and len(calls) == 3
    assert calls[0]["reasoning_effort"] == "none" and calls[0]["max_tokens"] <= 800


def test_error_raised_for_bad_key():
    try:
        run(["qwen/qwen3.8-27b"], lambda j, n: R(401, text='{"error":"invalid key"}'))
    except RuntimeError as e:
        assert "401" in str(e)
    else:
        raise AssertionError("мала бути помилка")


def test_rate_limit_waits_and_retries(monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr(brain.asyncio, "sleep", no_sleep)
    def resp(j, n):
        if n == 1:
            return R(429, text='{"error":{"message":"Please try again in 917.14ms"}}')
        return ok("Готово")
    out, calls = run(["qwen/qwen3.8-27b"], resp)
    assert out == "Готово" and len(calls) == 2


def test_rate_limit_switches_to_backup_model(monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr(brain.asyncio, "sleep", no_sleep)
    def resp(j, n):
        if j["model"] == "qwen/qwen3.8-27b":
            return R(429, text='{"error":{"message":"Please try again in 40s"}}')
        return ok("Запасна")
    out, calls = run(["qwen/qwen3.8-27b", "openai/gpt-oss-120b"], resp)
    assert out == "Запасна" and calls[-1]["model"] == "openai/gpt-oss-120b"
    assert isinstance(calls[-1]["messages"][1]["content"], str)  # фото прибрано для текстової моделі
