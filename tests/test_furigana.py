"""Verify useful ruby annotations while preserving the translated text."""

import unittest

from furigana import furigana_segments


class FuriganaTests(unittest.TestCase):
    def test_kanji_reading_and_okurigana(self):
        self.assertEqual(furigana_segments("食べる"), [("食", "た"), ("べる", None)])
        self.assertEqual(furigana_segments("お茶"), [("お", None), ("茶", "ちゃ")])

    def test_preserves_original_spacing_and_kana(self):
        sentence = "東京 へ 行きます"
        parts = furigana_segments(sentence)
        self.assertEqual("".join(surface for surface, _ in parts), sentence)
        self.assertIn(("東京", "とうきょう"), parts)
        self.assertIn(("へ", None), parts)


if __name__ == "__main__":
    unittest.main()
