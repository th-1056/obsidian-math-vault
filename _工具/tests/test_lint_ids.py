"""校验既有数字编号与教材附录、性质编号的兼容性。"""
from pathlib import Path
import importlib.util
import unittest

LINT = Path(__file__).resolve().parents[1] / "lint.py"
SPEC = importlib.util.spec_from_file_location("vault_lint", LINT)
lint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lint)


class IdFormatTests(unittest.TestCase):
    def test_existing_numeric_ids(self):
        for value in ["数分-定理1.5.1", "线代-定义1.1", "统推-例7.3.2",
                      "数分-作业1.5-3", "线代-作业8B-2"]:
            with self.subTest(value=value):
                self.assertIsNotNone(lint.ID_RE.fullmatch(value))

    def test_original_appendix_and_property_ids(self):
        for value in ["统推-定义A.1.1", "统推-定理A.6.4", "统推-例A.2.1",
                      "统推-性质4.1.5", "统推-性质4.2.1", "统推-算法5.6"]:
            with self.subTest(value=value):
                self.assertIsNotNone(lint.ID_RE.fullmatch(value))

    def test_invalid_ids_remain_invalid(self):
        for value in ["统推-随意4.1.1", "统推-定理A..1", "统推-定理AA.1",
                      "统推-定理A", "统推-性质bad", "统推-定理-1",
                      "统 推-定义1.1", "统推-定理1.1junk", "统推-算法foo"]:
            with self.subTest(value=value):
                self.assertIsNone(lint.ID_RE.fullmatch(value))


if __name__ == "__main__":
    unittest.main()
