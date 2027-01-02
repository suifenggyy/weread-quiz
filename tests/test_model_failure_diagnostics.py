"""请求预算、图片解析结构诊断与 daily 蒙答日志回归。"""
import time

import httpx
import pytest
from PIL import Image

from weread_quiz.errors import AnswerUnavailable, RecognitionTimeout
from weread_quiz.vision import VisionService


@pytest.mark.parametrize("requested", [0.1, 1.0, 3.0, 6.0])
def test_http_read_timeout_uses_full_requested_budget(requested):
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test")
    options = vision._timeout_option(requested)
    assert options["timeout"].read == pytest.approx(requested)
    assert options["timeout"].connect == pytest.approx(requested)


def test_http_timeout_is_clamped_by_remaining_deadline(monkeypatch):
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test")
    options = vision._timeout_option(3.0, deadline=101.5)
    assert options["timeout"].read == pytest.approx(1.5)


def test_http_timeout_keeps_service_ceiling():
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test", timeout=2.0)
    options = vision._timeout_option(3.0, deadline=time.monotonic() + 10.0)
    assert options["timeout"].read == pytest.approx(2.0)


def test_expired_http_deadline_is_rejected_before_request(monkeypatch):
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test")
    with pytest.raises(RecognitionTimeout):
        vision._timeout_option(3.0, deadline=100.0)


def test_http_timeout_at_phase_budget_is_a_phase_timeout(monkeypatch):
    """请求超时上限等于阶段预算时，超时就是阶段到点，不能降级成普通失败。

    阶段截止时间在 HTTP 客户端准备**之前**算出，客户端准备要花掉几毫秒，
    截止时间因此比请求超时上限更远 —— 只比「截止时间 - 现在」会漏判。
    """
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    def handle(request):
        now[0] += 0.14  # 超时比阶段截止时间早 10ms 返回。
        raise httpx.ReadTimeout("timeout", request=request)

    with VisionService("http://example.invalid", "test", "test") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        with pytest.raises(RecognitionTimeout, match="request_timeout"):
            vision.answer_from_text("题目", 2, timeout=0.15, deadline=100.15)


@pytest.mark.parametrize("request_timeout,service_timeout,deadline", [
    (1.0, 10.0, 109.0),
    (None, 1.0, 109.0),
    (1.0, 10.0, None),
])
def test_short_http_timeout_preserves_legacy_none_and_client_reuse(
        monkeypatch, request_timeout, service_timeout, deadline):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    requests = []

    def handle(request):
        requests.append(request)
        if len(requests) == 1:
            now[0] += 1.0
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"answer_index":1}'}}],
        })

    with VisionService("http://example.invalid", "test", "test",
                       timeout=service_timeout) as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        assert vision.answer_from_text("题目", 2, timeout=request_timeout,
                                       deadline=deadline) is None
        assert vision.answer_from_text("题目", 2, deadline=deadline) == 1
    assert len(requests) == 2


def test_unspecified_http_timeout_keeps_client_default():
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test")
    assert vision._timeout_option(None) == {}


@pytest.mark.parametrize("body,reason", [
    ("", "empty_response"),
    ("PRIVATE_RESPONSE", "missing_json"),
    ("{PRIVATE_RESPONSE}", "invalid_json"),
    ('[{"stem":"PRIVATE_RESPONSE"}]', "invalid_shape"),
    ('{"options":["PRIVATE_RESPONSE"],"answer":0}', "missing_stem"),
    ('{"stem":"","options":[],"answer":-1}', "empty_stem"),
    ('{"stem":"PRIVATE_RESPONSE","answer":0}', "missing_options"),
    ('{"stem":"PRIVATE_RESPONSE","options":[],"answer":0}', "empty_options"),
    ('{"stem":"PRIVATE_RESPONSE","options":"not a list","answer":0}', "invalid_options"),
    ('{"stem":"PRIVATE_RESPONSE","options":[""],"answer":0}', "empty_option"),
])
def test_image_parse_failure_has_safe_specific_reason(monkeypatch, body, reason):
    from weread_quiz.vision import parse_vision_response

    logs = []
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test", timing_sink=logs.append)
    monkeypatch.setattr(vision, "recognize", lambda *args, **kwargs: body)
    with pytest.raises(AnswerUnavailable):
        parse_vision_response(body)
    with pytest.raises(AnswerUnavailable):
        vision.read_question(Image.new("RGB", (430, 788)), deadline=time.monotonic() + 6.0)
    assert any(f"parse_reason={reason}" in line for line in logs)
    assert all("PRIVATE_RESPONSE" not in line and "PRIVATE_KEY" not in line for line in logs)
    assert all("content_empty=True" not in line for line in logs)


def test_image_parse_failure_reports_whole_read_elapsed_time(monkeypatch):
    logs = []
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test", timing_sink=logs.append)

    def recognize(*args, **kwargs):
        now[0] += 2.5
        return '{"stem":"","options":[],"answer":-1}'

    monkeypatch.setattr(vision, "recognize", recognize)
    with pytest.raises(AnswerUnavailable, match="invalid_response"):
        vision.read_question(Image.new("RGB", (430, 788)), deadline=106.0)
    assert any("elapsed_ms=2500" in line and "remaining_ms=3500" in line for line in logs)
    assert not any("elapsed=0.000s" in line for line in logs)


def test_parse_reason_never_uses_arbitrary_exception_text(monkeypatch):
    import weread_quiz.vision as module

    logs = []
    vision = VisionService("http://example.invalid", "PRIVATE_KEY", "test", timing_sink=logs.append)
    monkeypatch.setattr(vision, "recognize", lambda *args, **kwargs: "PRIVATE_RESPONSE")

    def broken_parser(body):
        raise ValueError("PRIVATE_EXCEPTION")

    monkeypatch.setattr(module, "parse_vision_response", broken_parser)
    with pytest.raises(AnswerUnavailable):
        vision.read_question(Image.new("RGB", (430, 788)), deadline=time.monotonic() + 6.0)
    assert any("parse_reason=unexpected_parse_error" in line for line in logs)
    assert all("PRIVATE_EXCEPTION" not in line and "PRIVATE_RESPONSE" not in line for line in logs)


_UNSUPPORTED = ('{"error":{"message":"{\\"error\\":{\\"message\\":\\"model \\\\\\"x\\\\\\" is not '
                'accessible\\",\\"code\\":\\"unsupported_api_for_model\\"}}\\n","type":"error"}}')


def test_http_failure_summary_records_status_and_error_code():
    """deadline 模式下 HTTP 4xx 也要在日志里留状态码，不能只写 http_status。"""
    logs = []
    with VisionService("http://example.invalid", "test", "x",
                       timing_sink=logs.append) as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(400, text=_UNSUPPORTED)))
        assert vision.answer_from_text(
            "题目", 2, timeout=5.0, deadline=time.monotonic() + 5.0) is None
    failure = [line for line in logs if line.startswith("模型失败")]
    assert failure and "status=400 error_code=unsupported_api_for_model" in failure[0]
    assert "accessible" not in failure[0]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_check_access_rejects_config_errors(status):
    from weread_quiz.errors import ModelAccessError

    with VisionService("http://example.invalid", "test", "x") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text=_UNSUPPORTED)))
        with pytest.raises(ModelAccessError, match="unsupported_api_for_model"):
            vision.check_access()


@pytest.mark.parametrize("response,expected", [
    (lambda request: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]}), None),
    (lambda request: httpx.Response(503, text="busy"), "status=503"),
])
def test_check_access_tolerates_transient_problems(response, expected):
    with VisionService("http://example.invalid", "test", "x") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(response))
        assert vision.check_access() == expected


def _responses_server(answer='{"answer_index":1}', status="completed", reason=None):
    """只认 /responses 的服务端（模拟 Copilot 代理上的 gpt-6 系列）。"""
    seen = []

    def handle(request):
        import json
        seen.append((request.url.path, json.loads(request.content)))
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(400, text=_UNSUPPORTED)
        return httpx.Response(200, json={
            "status": status,
            "incomplete_details": {"reason": reason} if reason else None,
            "output": [
                {"type": "reasoning", "summary": []},
                {"type": "message", "content": [{"type": "output_text", "text": answer}]},
            ],
            "usage": {"input_tokens": 40, "output_tokens": 30, "total_tokens": 70},
        })
    return handle, seen


def test_check_access_switches_to_responses_and_answers():
    handle, seen = _responses_server()
    logs = []
    with VisionService("http://example.invalid/v1", "test", "gpt-x",
                       timing_sink=logs.append) as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        assert vision.check_access() is None
        assert vision.wire_api == "responses"
        assert any("已改用 /responses" in line for line in logs)

        assert vision.answer_from_text("题目", 3, timeout=5.0,
                                       deadline=time.monotonic() + 5.0) == 1
        path, payload = seen[-1]
        assert path == "/v1/responses"
        assert "temperature" not in payload and payload["max_output_tokens"] > 0
        assert payload["input"][0]["content"] == [{"type": "input_text", "text": "题目"}]

        vision.recognize(Image.new("RGB", (8, 8)), "读图")
        content = seen[-1][1]["input"][0]["content"]
        assert [part["type"] for part in content] == ["input_text", "input_image"]
        assert content[1]["image_url"].startswith("data:image/jpeg;base64,")

    usage = vision.usage.snapshot()
    assert (usage.prompt_tokens, usage.completion_tokens) == (80, 60)


def test_responses_truncation_maps_to_length():
    handle, _ = _responses_server(answer="", status="incomplete", reason="max_output_tokens")
    logs = []
    with VisionService("http://example.invalid/v1", "test", "gpt-x",
                       timing_sink=logs.append) as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        vision.check_access()
        assert vision.answer_from_text("题目", 3, timeout=5.0,
                                       deadline=time.monotonic() + 5.0) is None
    assert any("reason=empty_content" in line and "finish_reason=length" in line
               for line in logs)


def test_check_access_keeps_chat_when_responses_also_fails():
    from weread_quiz.errors import ModelAccessError

    with VisionService("http://example.invalid/v1", "test", "x") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(404, text='{"error":{"code":"model_not_found"}}')))
        with pytest.raises(ModelAccessError, match="model_not_found.*chat/completions"):
            vision.check_access()
        assert vision.wire_api == "chat"


def test_check_access_tries_responses_when_chat_probe_times_out():
    def handle(request):
        if request.url.path.endswith("/chat/completions"):
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"status": "completed", "output": []})

    with VisionService("http://example.invalid/v1", "test", "x") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        assert vision.check_access() is None
        assert vision.wire_api == "responses"


def test_unsupported_api_during_run_switches_next_request_to_responses():
    handle, seen = _responses_server()
    with VisionService("http://example.invalid/v1", "test", "gpt-x") as vision:
        vision._client = httpx.Client(transport=httpx.MockTransport(handle))
        assert vision.answer_from_text("题目", 3, timeout=5.0,
                                       deadline=time.monotonic() + 5.0) is None
        assert vision.answer_from_text("题目", 3, timeout=5.0,
                                       deadline=time.monotonic() + 5.0) == 1
    assert [path for path, _ in seen] == ["/v1/chat/completions", "/v1/responses"]
