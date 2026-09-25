import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from convert_theme import color


class ColorContract(unittest.TestCase):
    def test_weasel_default_abgr(self):
        self.assertEqual(color("0xFFBA14"), "#14baffff")
        self.assertEqual(color("0xDDD71B"), "#1bd7ddff")

    def test_transparent_and_opaque_black_differ(self):
        self.assertEqual(color("0x000000"), "#000000ff")
        self.assertEqual(color("0x00000000"), "#00000000")

    def test_explicit_formats(self):
        self.assertEqual(color("0x80123456", "argb"), "#12345680")
        self.assertEqual(color("0x12345680", "rgba"), "#12345680")
        self.assertEqual(color("#123", "rgba"), "#112233ff")


if __name__ == "__main__":
    unittest.main()
