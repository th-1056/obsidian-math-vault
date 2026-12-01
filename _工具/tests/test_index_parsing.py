"""索引修复回归：YAML转义、带别名的表格链接和代码示例。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import index


class IndexParsingTests(unittest.TestCase):
    def test_yaml_single_quote_escape(self):
        self.assertEqual(index.parse_scalar("'Arzelà''s theorem'"), "Arzelà's theorem")

    def test_yaml_double_quote_backslashes(self):
        self.assertEqual(index.parse_scalar(r'"面积$2\\pi$"'), '面积$2\\pi$')

    def test_double_quote_unicode_and_yaml_specific_escapes(self):
        self.assertEqual(index.parse_scalar(r'"\u03c0\x20\_"'), 'π \u00a0')

    def test_list_embedded_quotes_commas_and_apostrophes(self):
        self.assertEqual(index.split_inline_list(r'''"a\"b, c", 'Abel''s theorem', Abel's theorem'''),
                         ['a"b, c', "Abel's theorem", "Abel's theorem"])

    def test_inline_hash_inside_quoted_list_is_preserved(self):
        fm,_=index.parse_frontmatter('---\naliases: ["a # b", "c"] # comment\n---\n正文')
        self.assertEqual(fm['aliases'], ['a # b','c'])

    def test_invalid_double_quote_escape_is_not_silently_accepted(self):
        with self.assertRaises(ValueError): index.parse_scalar(r'"\overline{x}"')

    def test_table_alias_and_heading_targets(self):
        self.assertEqual(index.link_targets(r'| [[目录/笔记.md\|名称]] | [[定理 A#证明|证]] |'),
                         ['目录/笔记.md','定理 A'])

    def test_code_samples_are_not_live_links(self):
        text='`[[假链接]]`\n```text\n[[代码示例]]\n```\n<!-- [[注释]] -->\n[[真实链接]]'
        self.assertEqual(index.link_targets(text), ['真实链接'])

    def test_list_and_boolean_user_fields(self):
        fm,body=index.parse_frontmatter('---\nmastery: 2\nlast_review: 2026-10-25\nstar: true\ndepends_on:\n  - "[[定义 A]]"\n---\n正文')
        self.assertEqual(fm['mastery'],2)
        self.assertEqual(fm['last_review'],'2026-10-25')
        self.assertIs(fm['star'],True)
        self.assertEqual(fm['depends_on'],['[[定义 A]]'])
        self.assertEqual(body,'正文')


if __name__=='__main__': unittest.main()
