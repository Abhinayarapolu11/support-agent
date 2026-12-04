"""LLM base, fakes, limits, pricing, OpenAI-compatible provider, router, config."""
import json
import math

import httpx
import pytest

from helpers import DATA, FakeClock

pytestmark = pytest.mark.filterwarnings("ignore")


def M(role, content):
    from app.llm.base import LLMMessage

    return LLMMessage(role, content)


async def collect(gen_kwargs_target, **kw):
    tokens = []

    async def on_token(t):
        tokens.append(t)

    res = await gen_kwargs_target.generate([M("user", "hello there")], max_tokens=50, on_token=on_token, **kw)
    return res, tokens


# ------------------------------------------------------------------ limits

def test_rate_limiter():
    from app.llm.limits import RateLimiter

    clk = FakeClock()
    rl = RateLimiter(rpm=2, tpm=100, clock=clk)
    assert (rl.rpm, rl.tpm) == (2, 100)
    assert rl.can_afford(50)
    rl.record(50)
    assert rl.can_afford(50)
    rl.record(50)
    assert not rl.can_afford(1) and rl.wait_time(1) == pytest.approx(60)
    clk.advance(30)
    assert rl.wait_time(1) == pytest.approx(30)
    clk.advance(30)
    assert rl.can_afford(1) and rl.wait_time(1) == 0
    assert rl.wait_time(101) == math.inf and not rl.can_afford(101)
    rl2 = RateLimiter(rpm=10, tpm=100, clock=clk)
    rl2.record(60)
    clk.advance(10)
    rl2.record(30)
    assert not rl2.can_afford(20) and rl2.wait_time(20) == pytest.approx(50)


def test_circuit_breaker():
    from app.llm.limits import CircuitBreaker

    clk = FakeClock()
    cb = CircuitBreaker(failure_threshold=3, reset_after_s=30, clock=clk)
    cb.record_failure(); cb.record_failure()
    assert cb.state == "closed" and cb.allow()
    cb.record_failure()
    assert cb.state == "open" and not cb.allow()
    clk.advance(29.9)
    assert cb.state == "open"
    clk.advance(0.1)
    assert cb.state == "half_open" and cb.allow() and not cb.allow()
    cb.record_failure()
    assert cb.state == "open" and not cb.allow()
    clk.advance(30)
    assert cb.allow()
    cb.record_success()
    assert cb.state == "closed" and cb.allow() and cb.allow()


def test_pricing():
    from app.llm.base import LLMUsage
    from app.llm.pricing import ModelPrice, estimate_cost

    u = LLMUsage(1_000_000, 1_000_000)
    assert estimate_cost(u, ModelPrice(0.1, 0.5, True)) == pytest.approx((0.6, 0.0))
    assert estimate_cost(u, ModelPrice(0.1, 0.5, False)) == pytest.approx((0.6, 0.6))


# ------------------------------------------------------------------ fakes

async def test_scripted_llm():
    from app.llm.base import LLMError, LLMUsage
    from app.llm.fake import PartialThenError, ScriptedLLM

    llm = ScriptedLLM(["Hello big world", LLMError("timeout"), lambda msgs: f"echo {len(msgs)}",
                       PartialThenError("Hello wor", LLMError("server_error"))])
    res, tokens = await collect(llm)
    assert res.text == "Hello big world" and tokens == ["Hello ", "big ", "world"]
    assert res.usage.estimated and res.provider == "scripted" and res.model == "scripted-1"
    with pytest.raises(LLMError) as e:
        await collect(llm)
    assert e.value.kind == "timeout"
    assert (await collect(llm))[0].text == "echo 1"
    with pytest.raises(LLMError):
        await collect(llm)
    assert len(llm.calls) == 4
    with pytest.raises(LLMError) as e:
        await collect(llm)
    assert e.value.kind == "server_error"
    fixed = ScriptedLLM(["x"], usage=LLMUsage(10, 2))
    assert (await collect(fixed))[0].usage == LLMUsage(10, 2)


async def test_demo_fake_llm():
    from app.llm.fake import DemoFakeLLM

    llm = DemoFakeLLM()
    ev = {"question": "q", "tier": None, "evidence": [{"id": "E1", "text": "Refunds take 5 days."}], "recent": []}
    r = await llm.generate([M("system", "s"), M("user", json.dumps(ev))], max_tokens=50)
    assert r.text == "Refunds take 5 days. [E1]" and r.provider == "demo-fake"
    empty = await llm.generate([M("user", json.dumps({**ev, "evidence": []}))], max_tokens=50)
    assert empty.text == "INSUFFICIENT"
    it = await llm.generate([M("user", json.dumps({"message": "m", "intents": ["a"]}))], max_tokens=50)
    assert json.loads(it.text) == {"intent": "unknown"}
    pl = await llm.generate([M("user", json.dumps({"message": "m", "action_intents": ["a"]}))], max_tokens=50)
    assert json.loads(pl.text) == {"steps": []}


# ------------------------------------------------------------------ OpenAI-compatible provider

def sse(chunks):
    return "".join(f"data: {c if isinstance(c, str) else json.dumps(c)}\n\n" for c in chunks).encode()


def provider(handler, **kw):
    from app.llm.openai_compat import OpenAICompatProvider

    return OpenAICompatProvider("groq-main", "https://api.test/v1", "k", "m",
                                transport=httpx.MockTransport(handler), **kw)


async def test_provider_streams_and_builds_request():
    captured = []

    def handler(request):
        captured.append(request)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse([
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
            {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 7,
                                      "prompt_tokens_details": {"cached_tokens": 4}}},
            "[DONE]"]))

    p = provider(handler, extra_body={"reasoning_effort": "low"})
    tokens = []

    async def on_token(t):
        tokens.append(t)

    res = await p.generate([M("system", "s"), M("user", "u")], max_tokens=50, json_mode=True, on_token=on_token)
    assert (res.text, tokens, res.provider, res.model) == ("Hello", ["Hel", "lo"], "groq-main", "m")
    assert (res.usage.input_tokens, res.usage.output_tokens, res.usage.cached_tokens, res.usage.estimated) == (12, 7, 4, False)
    assert res.first_token_ms is not None and res.latency_ms >= 0
    req = captured[0]
    assert str(req.url) == "https://api.test/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer k"
    body = json.loads(req.content)
    assert body["model"] == "m" and body["stream"] is True and body["max_tokens"] == 50
    assert body["temperature"] == 0.0 and body["stream_options"] == {"include_usage": True}
    assert body["messages"] == [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert body["response_format"] == {"type": "json_object"} and body["reasoning_effort"] == "low"


async def test_provider_usage_variants():
    def groq(request):
        return httpx.Response(200, content=sse([{"choices": [{"delta": {"content": "Hello"}}],
                                                 "x_groq": {"usage": {"prompt_tokens": 5, "completion_tokens": 2}}},
                                                "[DONE]"]))

    r = await provider(groq).generate([M("user", "u")], max_tokens=5)
    assert (r.usage.input_tokens, r.usage.output_tokens, r.usage.cached_tokens) == (5, 2, 0)

    captured = []

    def none(request):
        captured.append(json.loads(request.content))
        return httpx.Response(200, content=sse([{"choices": [{"delta": {"content": "Hello"}}]}, "[DONE]"]))

    r = await provider(none).generate([M("user", "u")], max_tokens=5)
    assert r.usage.estimated and r.usage.output_tokens == 2
    assert "response_format" not in captured[0]


@pytest.mark.parametrize("status,headers,kind,retry_after", [
    (429, {"retry-after": "2"}, "rate_limit", 2.0),
    (429, {}, "rate_limit", None),
    (401, {}, "auth", None),
    (400, {}, "bad_request", None),
    (503, {}, "server_error", None),
])
async def test_provider_http_errors(status, headers, kind, retry_after):
    from app.llm.base import LLMError

    p = provider(lambda request: httpx.Response(status, headers=headers, content=b"{}"))
    with pytest.raises(LLMError) as e:
        await p.generate([M("user", "u")], max_tokens=5)
    assert (e.value.kind, e.value.retry_after) == (kind, retry_after)


@pytest.mark.parametrize("exc,kind", [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "server_error")])
async def test_provider_transport_errors(exc, kind):
    from app.llm.base import LLMError

    def handler(request):
        raise exc("boom", request=request)

    with pytest.raises(LLMError) as e:
        await provider(handler).generate([M("user", "u")], max_tokens=5)
    assert e.value.kind == kind


# ------------------------------------------------------------------ router

def slot(llm, *, limiter=None, clock=None):
    from app.llm.limits import CircuitBreaker
    from app.llm.pricing import ModelPrice
    from app.llm.router import ProviderSlot

    return ProviderSlot(provider=llm, limiter=limiter, price=ModelPrice(0.1, 0.5, True),
                        breaker=CircuitBreaker(clock=clock or FakeClock()))


def scripted(name, responses):
    from app.llm.fake import ScriptedLLM

    return ScriptedLLM(responses, name=name)


def router(slots, clk, **kw):
    from app.llm.router import LLMRouter

    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)
        clk.advance(s)

    return LLMRouter(slots, clock=clk, sleep=fake_sleep, **kw), sleeps


async def test_router_fallback_on_timeout():
    from app.llm.base import LLMError

    clk = FakeClock()
    p1, p2 = scripted("p1", [LLMError("timeout")]), scripted("p2", ["ok"])
    r, _ = router([slot(p1, clock=clk), slot(p2, clock=clk)], clk)
    res, tokens = await collect(r)
    assert res.provider == "p2" and res.text == "ok"
    assert [s["name"] for s in r.status()] == ["p1", "p2"]
    assert set(r.status()[0]) >= {"name", "model", "circuit", "cooldown_until"}
    assert r.price_for("p2").input_per_m == 0.1


async def test_router_rate_limit_cooldown():
    from app.llm.base import LLMError

    clk = FakeClock()
    p1 = scripted("p1", [LLMError("rate_limit", retry_after=30), "back", LLMError("rate_limit")] + ["late"])
    p2 = scripted("p2", ["a", "b", "c", "d"])
    r, _ = router([slot(p1, clock=clk), slot(p2, clock=clk)], clk)
    assert (await collect(r))[0].provider == "p2"
    assert (await collect(r))[0].provider == "p2" and len(p1.calls) == 1
    clk.advance(31)
    assert (await collect(r))[0].text == "back"
    assert (await collect(r))[0].provider == "p2"          # p1 rate limited again, no retry-after
    clk.advance(19)
    assert (await collect(r))[0].provider == "p2"          # default cooldown is 20 s
    clk.advance(2)
    assert (await collect(r))[0].text == "late"


async def test_router_circuit_breaker():
    from app.llm.base import LLMError

    clk = FakeClock()
    p1 = scripted("p1", [LLMError("timeout")] * 3 + ["recovered"])
    p2 = scripted("p2", ["x"] * 5)
    r, _ = router([slot(p1, clock=clk), slot(p2, clock=clk)], clk)
    for _ in range(4):
        assert (await collect(r))[0].provider == "p2"
    assert len(p1.calls) == 3 and r.status()[0]["circuit"] == "open"
    clk.advance(30)
    assert (await collect(r))[0].text == "recovered" and r.status()[0]["circuit"] == "closed"


async def test_router_budget_skip_wait_and_record():
    from app.llm.base import LLMError, LLMUsage
    from app.llm.fake import ScriptedLLM
    from app.llm.limits import RateLimiter
    from app.llm.router import AllProvidersFailed

    clk = FakeClock()
    lim = RateLimiter(rpm=1, tpm=10_000, clock=clk)
    lim.record(1)
    p1, p2 = scripted("p1", ["never"]), scripted("p2", [LLMError("server_error")])
    r, sleeps = router([slot(p1, limiter=lim, clock=clk), slot(p2, clock=clk)], clk, max_wait_s=2.0)
    with pytest.raises(AllProvidersFailed) as e:
        await collect(r)
    assert e.value.attempts == [("p1", "budget"), ("p2", "server_error")] and p1.calls == []

    # A short wait (<= max_wait_s) is slept through, then usage is recorded on the limiter.
    clk2 = FakeClock(100.0)
    p3 = ScriptedLLM(["fine"], name="p3", usage=LLMUsage(100, 20))
    lim3 = RateLimiter(rpm=2, tpm=1000, clock=clk2)
    lim3.record(990)                                       # t=100, leaves the window at t=160
    clk2.advance(59)                                       # t=159 -> 1 s to wait
    r2, sleeps2 = router([slot(p3, limiter=lim3, clock=clk2)], clk2, max_wait_s=2.0)
    assert (await collect(r2))[0].text == "fine" and sleeps2 == [pytest.approx(1.0)]
    assert lim3.can_afford(880) and not lim3.can_afford(881)


async def test_router_chaos_and_all_fail():
    from app.llm.base import LLMError
    from app.llm.router import AllProvidersFailed
    from app.tools.chaos import ChaosConfig

    clk = FakeClock()
    p1, p2 = scripted("p1", ["skip me"]), scripted("p2", ["used"])
    r, _ = router([slot(p1, clock=clk), slot(p2, clock=clk)], clk,
                  chaos=ChaosConfig(llm_force_error={"p1": "rate_limit"}))
    assert (await collect(r))[0].text == "used" and p1.calls == []
    q1, q2 = scripted("q1", [LLMError("timeout")]), scripted("q2", [LLMError("server_error")])
    r2, _ = router([slot(q1, clock=clk), slot(q2, clock=clk)], clk)
    with pytest.raises(AllProvidersFailed) as e:
        await collect(r2)
    assert e.value.attempts == [("q1", "timeout"), ("q2", "server_error")]


async def test_router_mid_stream_reset():
    from app.llm.base import LLMError
    from app.llm.fake import PartialThenError

    clk = FakeClock()
    p1 = scripted("p1", [PartialThenError("Hello wor", LLMError("server_error"))])
    p2 = scripted("p2", ["Hi there"])
    r, _ = router([slot(p1, clock=clk), slot(p2, clock=clk)], clk)
    seen, resets = [], []

    async def on_token(t):
        seen.append(t)

    async def on_reset():
        resets.append(1)
        seen.append("<reset>")

    res = await r.generate([M("user", "x")], max_tokens=10, on_token=on_token, on_reset=on_reset)
    assert res.text == "Hi there" and seen == ["Hello ", "wor", "<reset>", "Hi ", "there"]

    q1, q2 = scripted("q1", [LLMError("timeout")]), scripted("q2", ["ok"])
    r2, _ = router([slot(q1, clock=clk), slot(q2, clock=clk)], clk)
    resets.clear()
    await r2.generate([M("user", "x")], max_tokens=10, on_token=on_token, on_reset=on_reset)
    assert resets == []


# ------------------------------------------------------------------ provider config

def test_load_providers():
    from app.llm.openai_compat import OpenAICompatProvider
    from app.llm.providers import load_providers

    path = DATA / "providers.yaml"
    slots = load_providers(path, {"GROQ_API_KEY": "x"})
    assert [s.provider.name for s in slots] == ["groq-main", "groq-alt"]
    assert isinstance(slots[0].provider, OpenAICompatProvider)
    assert slots[0].provider.model == "openai/gpt-oss-120b"
    assert (slots[0].limiter.rpm, slots[0].limiter.tpm) == (24, 6400)
    assert (slots[0].price.input_per_m, slots[0].price.output_per_m, slots[0].price.free_tier) == (0.10, 0.50, True)
    assert load_providers(path, {}) == [] and load_providers(path, {"GROQ_API_KEY": ""}) == []
    every = {"GROQ_API_KEY": "a", "GEMINI_API_KEY": "b", "OPENROUTER_API_KEY": "c"}
    assert [s.provider.name for s in load_providers(path, every)] == ["groq-main", "groq-alt", "gemini", "openrouter"]


def test_build_router(test_settings):
    from app.llm.providers import build_router

    assert build_router(test_settings(), env={}).status()[0]["name"] == "demo-fake"
    assert build_router(test_settings(llm_mode="live"), env={}).status()[0]["name"] == "demo-fake"
    assert build_router(test_settings(llm_mode="live"), env={"GROQ_API_KEY": "x"}).status()[0]["name"] == "groq-main"
