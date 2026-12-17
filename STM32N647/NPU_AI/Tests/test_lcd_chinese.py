"""Ensure every Chinese character used by the LCD has an embedded glyph."""
from pathlib import Path
import re
import unittest


P = Path(__file__).resolve().parents[1]
SOURCE = P / "SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/ecg_lcd_ui.c"


class LcdChineseTests(unittest.TestCase):
    def test_all_displayed_chinese_characters_have_glyphs(self):
        source = SOURCE.read_text(encoding="utf-8")
        available = {int(item, 16) for item in re.findall(r"\{0x([0-9A-Fa-f]{6})u,\{", source)}
        phrases = re.findall(r'draw_cn\([^\n]*?"([^"]+)"', source)
        phase_match = re.search(r'static const char \*phases\[\]=\{([^;]+)\};', source)
        self.assertIsNotNone(phase_match)
        phrases.extend(re.findall(r'"([^"]+)"', phase_match.group(1)))
        required = set()
        for phrase in phrases:
            for character in phrase:
                if ord(character) > 127:
                    encoded = character.encode("utf-8")
                    self.assertEqual(len(encoded), 3)
                    required.add(int.from_bytes(encoded, "big"))
        self.assertTrue(required)
        self.assertEqual(required - available, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)
