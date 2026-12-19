"""Check parsing and error messages without depending on the network."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from quick_translate import translate


class Response(io.BytesIO):
    """Minimal context-manager response for urllib's JSON reader."""


class TranslateTests(unittest.TestCase):
    def test_joins_all_translation_segments(self):
        payload = [[['Xin ', 'Hello'], ['chào', 'world']]]
        with patch("urllib.request.urlopen", return_value=Response(json.dumps(payload).encode())):
            self.assertEqual(translate("Hello world", "vi"), "Xin chào")

    def test_rate_limit_has_readable_error(self):
        error = HTTPError("https://example.invalid", 429, "Too Many Requests", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "giới hạn"):
                translate("Hello", "ja")

    def test_invalid_response_has_readable_error(self):
        with patch("urllib.request.urlopen", return_value=Response(b"{}")):
            with self.assertRaisesRegex(RuntimeError, "không hợp lệ"):
                translate("Hello", "en")


if __name__ == "__main__":
    unittest.main()
