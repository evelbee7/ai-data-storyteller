"""Тести LLMClient — транспорт до Ollama повністю замокано через httpx.MockTransport."""

import json

import httpx
import pytest

from app.config import Settings
from app.core.llm import (
    LLMClient,
    LLMConnectionError,
    LLMResponseError,
    build_client_from_settings,
)


def make_client(handler, **kwargs) -> LLMClient:
    transport = httpx.MockTransport(handler)
    defaults = dict(timeout_s=5, temperature=0.3)
    defaults.update(kwargs)
    return LLMClient("http://ollama:11434", "qwen-test", transport=transport, **defaults)


class TestGenerateRawSuccess:
    def test_returns_parsed_dict_and_payload_contract(self):
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["body"] = json.loads(request.content)
            return httpx.Response(
                200, json={"response": '{"executive_summary": "все ок"}', "done": True}
            )

        client = make_client(handler)
        result = client.generate_raw(system="системний промпт", prompt="промпт користувача")

        assert result == {"executive_summary": "все ок"}

        # контракт запиту до Ollama (розділ 4.3 плану)
        assert captured["url"] == "http://ollama:11434/api/generate"
        body = captured["body"]
        assert body["model"] == "qwen-test"
        assert body["format"] == "json"
        assert body["stream"] is False
        assert body["system"] == "системний промпт"
        assert body["prompt"] == "промпт користувача"
        assert body["options"]["temperature"] == 0.3
        # num_predict не передається, якщо не заданий
        assert "num_predict" not in body["options"]

    def test_num_predict_passed_when_set(self):
        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json={"response": "{}"})

        client = make_client(handler, num_predict=700)
        client.generate_raw(system="s", prompt="p")
        assert captured["body"]["options"]["num_predict"] == 700

    def test_json_with_newlines_parsed(self):
        def handler(request):
            text = '{\n  "a": 1,\n  "b": [2, 3]\n}'
            return httpx.Response(200, json={"response": text})

        assert make_client(handler).generate_raw("s", "p") == {"a": 1, "b": [2, 3]}


class TestGenerateRawResponseErrors:
    def test_invalid_json_text(self):
        def handler(request):
            return httpx.Response(200, json={"response": "це зовсім не json"})

        with pytest.raises(LLMResponseError, match="не є валідним JSON"):
            make_client(handler).generate_raw("s", "p")

    def test_json_but_not_dict(self):
        def handler(request):
            return httpx.Response(200, json={"response": "[1, 2, 3]"})

        with pytest.raises(LLMResponseError, match="не об'єкт"):
            make_client(handler).generate_raw("s", "p")

    def test_empty_response_field(self):
        def handler(request):
            return httpx.Response(200, json={"response": "   "})

        with pytest.raises(LLMResponseError, match="порожню"):
            make_client(handler).generate_raw("s", "p")

    def test_error_key_in_200_body(self):
        def handler(request):
            return httpx.Response(200, json={"error": "model 'x' not found, try pulling it first"})

        with pytest.raises(LLMResponseError, match="not found"):
            make_client(handler).generate_raw("s", "p")

    def test_http_404_with_error_json(self):
        def handler(request):
            return httpx.Response(404, json={"error": "model not found"})

        with pytest.raises(LLMResponseError, match="404"):
            make_client(handler).generate_raw("s", "p")

    def test_http_500_with_text_body(self):
        def handler(request):
            return httpx.Response(500, text="internal server error")

        with pytest.raises(LLMResponseError, match="500"):
            make_client(handler).generate_raw("s", "p")


class TestGenerateRawConnectionErrors:
    def test_connect_error(self):
        def handler(request):
            raise httpx.ConnectError("connection refused")

        with pytest.raises(LLMConnectionError, match="недоступний"):
            make_client(handler).generate_raw("s", "p")

    def test_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout("timed out")

        with pytest.raises(LLMConnectionError):
            make_client(handler).generate_raw("s", "p")

    def test_connection_error_is_llm_error_subclass(self):
        assert issubclass(LLMConnectionError, Exception)
        # fallout: звичайний Exception від транспорту не прокидається назовні як є
        def handler(request):
            raise httpx.RemoteProtocolError("server disconnected")

        with pytest.raises(LLMConnectionError):
            make_client(handler).generate_raw("s", "p")


class TestFactory:
    def test_build_client_from_settings(self):
        settings = Settings(
            ollama_url="http://llm-host:11434/",
            ollama_model="qwen2.5:3b",
            llm_timeout_s=7,
            llm_temperature=0.5,
        )
        client = build_client_from_settings(settings)
        assert client.base_url == "http://llm-host:11434"  # без слеша
        assert client.model == "qwen2.5:3b"
        assert client.temperature == 0.5
