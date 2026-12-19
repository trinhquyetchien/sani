"""Check parsing and error messages without depending on the network."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from quick_translate import (
    get_gemini_config,
    list_ollama_models,
    RateLimitError,
    translate,
    translate_with_gemini,
    translate_with_ollama,
)


class Response(io.BytesIO):
    """Minimal context-manager response for urllib's JSON reader."""


class TranslateTests(unittest.TestCase):
    def test_gemini_config_replaces_ollama_model(self):
        config = {"gemini_api_key": "fake-key", "gemini_model": "gemma3:latest"}
        with patch("quick_translate.load_config", return_value=config):
            api_key, model = get_gemini_config()
        self.assertEqual(api_key, "fake-key")
        self.assertEqual(model, "gemini-3.5-flash-lite")

    def test_joins_all_translation_segments(self):
        payload = [[['Xin ', 'Hello'], ['chào', 'world']]]
        with patch("urllib.request.urlopen", return_value=Response(json.dumps(payload).encode())):
            self.assertEqual(translate("Hello world", "vi"), "Xin chào")

    def test_rate_limit_has_readable_error(self):
        error = HTTPError("https://example.invalid", 429, "Too Many Requests", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RateLimitError, "rate limited"):
                translate("Hello", "ja")

    def test_invalid_response_has_readable_error(self):
        with patch("urllib.request.urlopen", return_value=Response(b"{}")):
            with self.assertRaisesRegex(RuntimeError, "Invalid"):
                translate("Hello", "en")

    def test_gemini_parses_json_translations(self):
        gemini_json = json.dumps(
            {
                "ja": "こんにちは",
                "en": "Hello",
                "zh-CN": "你好",
                "ko": "안녕하세요",
                "vi": "Xin chào",
            }
        )
        payload = {"candidates": [{"content": {"parts": [{"text": gemini_json}]}}]}
        with patch("urllib.request.urlopen", return_value=Response(json.dumps(payload).encode())):
            result = translate_with_gemini("Xin chào", "fake-key")
        self.assertEqual(result["ja"], "こんにちは")
        self.assertEqual(result["ko"], "안녕하세요")
        self.assertEqual(result["en"], "Hello")

    def test_gemini_invalid_key_error(self):
        error = HTTPError("https://example.invalid", 403, "Forbidden", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "API key error"):
                translate_with_gemini("Hello", "bad-key")

    def test_ollama_requests_each_target_language_separately(self):
        expected = {
            "ja": "こんにちは",
            "en": "Hello",
            "zh-CN": "你好",
            "ko": "안녕하세요",
            "vi": "Xin chào",
        }
        prompts = []

        def respond(request, timeout):
            prompt = json.loads(request.data)["messages"][0]["content"]
            prompts.append(prompt)
            code = ("ja", "en", "zh-CN", "ko", "vi")[len(prompts) - 1]
            payload = {"message": {"content": json.dumps({"translation": expected[code]})}}
            return Response(json.dumps(payload).encode())

        with patch("urllib.request.urlopen", side_effect=respond) as urlopen:
            result = translate_with_ollama("Xin chào")

        self.assertEqual(result, expected)
        self.assertEqual(urlopen.call_count, 5)
        self.assertIn("Japanese", prompts[0])
        self.assertIn("Vietnamese", prompts[-1])

    def test_lists_models_available_from_ollama(self):
        payload = {
            "models": [
                {"name": "qwen2.5:3b", "size": 1},
                {"name": "gemma3:latest", "size": 1},
                {"name": "qwen3.5:cloud", "size": 0, "remote_model": "qwen3.5:397b"},
            ]
        }
        with patch("urllib.request.urlopen", return_value=Response(json.dumps(payload).encode())):
            result = list_ollama_models("http://ollama.local:11434")
        self.assertEqual(result, ["gemma3:latest", "qwen2.5:3b"])


if __name__ == "__main__":
    unittest.main()
