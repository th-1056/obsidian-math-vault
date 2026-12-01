"""严格检查须拒绝未知宏，既有兼容模式与有效公式保持可用。"""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "_工具" / "check_math.js"
FIXTURES = ROOT / ".import" / "test_math_strict"


class StrictMathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        (FIXTURES / "valid.md").write_text(r"$\operatorname{Var}_*(X)=1$", encoding="utf-8", newline="\n")
        (FIXTURES / "unknown.md").write_text(r"$\Var_*(X)=1$", encoding="utf-8", newline="\n")
        (FIXTURES / "malformed.md").write_text(r"$\frac{1}{$", encoding="utf-8", newline="\n")

    def run_check(self, name, strict=True):
        args = ["node", str(CHECK)]
        if strict:
            args.append("--strict")
        return subprocess.run(args + [str(FIXTURES / name)], capture_output=True, text=True, encoding="utf-8")

    def test_valid_formula_passes(self):
        result = self.run_check("valid.md")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unknown_macro_fails_strict_check(self):
        result = self.run_check("unknown.md")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Undefined control sequence", result.stdout)

    def test_compatibility_mode_is_unchanged(self):
        self.assertEqual(self.run_check("unknown.md", strict=False).returncode, 0)

    def test_malformed_formula_still_fails(self):
        self.assertNotEqual(self.run_check("malformed.md").returncode, 0)


if __name__ == "__main__":
    unittest.main()
