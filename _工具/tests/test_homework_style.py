"""Read-only homework style guard: exact edits and conservative protections."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import homework_style as guard


TRANSCRIPT = "以下照录原册的个人手写转录，保留原有错误、删改及旁注。"
PROVENANCE = ("题目、我的原解、批改与参考解答均来自本次导入的整理册。"
              "保留原解中的错误和识别存疑；参考解答沿用整理册所标的补写、翻译或校订类别。")
LINK_NOTE = ("这些链接包含整题、小问或近似命题的关联；具体题设以本条题目为准，"
             "详细差异见[[数学分析1个人作业-来源对照与核验记录]]。")


class CleanupTests(unittest.TestCase):
    def clean(self, body):
        cleaned, actions = guard.cleanup_body(body)
        self.assertEqual(guard.cleanup_body(cleaned)[0], cleaned, "must be idempotent")
        self.assertEqual(actions, guard.violations(body))
        for action in actions:
            self.assertEqual(body[action['start']:action['end']], action['original_text'])
            if action['action'] != 'manual_review':
                self.assertEqual(action['removed_text'], action['original_text'])
        return cleaned, actions

    def test_classification_removes_whole_callout_and_preserves_next_same_quote(self):
        block = "> [!remark]+ 归类与关联\n> 本题归入 §1.1。\n> 相关知识：[[定义 二阶行列式]]。\n"
        following = "> [!exercise] 作业\n> 原题条件 $n>0$。\n"
        cleaned, actions = self.clean(block + following)
        self.assertEqual(cleaned, following)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]['removed_text'], block)

    def test_math_or_corrections_in_classification_are_manual(self):
        for text in ('$x=1$', '提示：利用归纳法。', '识读疑点：字迹不清。', '原稿此处写反。'):
            body = f'> [!remark]+ 归类与关联\n> {text}\n\n## 我的解答\n'
            with self.subTest(text=text):
                cleaned, actions = self.clean(body)
                self.assertEqual(cleaned, body)
                self.assertTrue(any(a['action'] == 'manual_review' for a in actions))

    def test_lazy_unquoted_classification_is_manual(self):
        body = '> [!remark]+ 归类与关联\n> 分类。\n此行可能仍属于提示框。\n'
        self.assertEqual(self.clean(body)[0], body)
        self.assertEqual(guard.violations(body)[0]['action'], 'manual_review')

    def test_nested_classification_does_not_eat_sibling(self):
        body = '> [!note] 外层\n> > [!remark]+ 归类与关联\n> > 分类\n> [!solution]- 解\n> $x=1$\n'
        self.assertEqual(self.clean(body)[0], '> [!note] 外层\n> [!solution]- 解\n> $x=1$\n')

    def test_exact_transcription_phrases(self):
        for phrase in (TRANSCRIPT,
                       '以下照录整理册中的手写转录，保留原解中的错误、删改与识别疑点；批改见下方折叠栏。',
                       '以下照录个人原稿，保留原解中的错误、删改和旁注。'):
            cleaned, actions = self.clean('## 我的解答\n' + phrase + '\n\n$x=2$\n')
            self.assertNotIn(phrase, cleaned)
            self.assertIn('$x=2$', cleaned)
            self.assertEqual(actions[0]['removed_text'], phrase + '\n')

    def test_unknown_transcription_extension_is_manual_not_lost(self):
        body = '## 我的解答\n' + TRANSCRIPT + ' 原稿还写有 $a_n=0$。\n'
        self.assertEqual(self.clean(body)[0], body)
        self.assertTrue(guard.violations(body))

    def test_empty_remark_removed_but_next_remark_kept(self):
        block = '> [!remark]+ 备注\n> ' + PROVENANCE + '\n>\n'
        next_block = '> [!remark]+ 识读疑点\n> $A_n$ 的下标不清。\n'
        self.assertEqual(self.clean(block + next_block)[0], next_block)

    def test_related_links_survive_generic_disclaimer(self):
        related = '> 同题或相关教材条目：[[作业 无理性|无理性]]。\n'
        body = '> [!remark]+ 备注\n> ' + PROVENANCE + '\n' + related + '> ' + LINK_NOTE + '\n'
        self.assertEqual(self.clean(body)[0], '> [!remark]+ 备注\n' + related)

    def test_other_generic_exact_line(self):
        phrase = '原稿与参考解答分栏保留；“本次推导”“本次计算”等表述沿用原册，指原册整理过程。'
        self.assertEqual(self.clean('> ' + phrase + '\n> 数学推理。\n')[0], '> 数学推理。\n')

    def test_reference_headings(self):
        for heading, expected in (
            ('> **中文参考解答（原册标注：原答案中文整理）**', '> **参考答案**'),
            ('> ### 中文参考解答：补写解答', '> ### 参考答案'),
            ('## 参考解答（原册 AI 整理）', '## 参考答案'),
            ('> **参考答案（原答案校订；补写证明）**', '> **参考答案**'),
            ('> **中文参考解答（原册标注：原答案中文整理（补全所引例题的证明））**', '> **参考答案**'),
            ('> ### 中文参考解答：原答案校订：题目与答案相差一个平方根项', '> ### 参考答案'),
            ('> __参考解答__', '> __参考答案__'),
        ):
            with self.subTest(heading=heading):
                self.assertEqual(self.clean(heading + '\n')[0], expected + '\n')

    def test_unknown_or_mathematical_reference_suffix_is_manual(self):
        for heading in ('> ### 参考答案（当 $a>0$ 时）', '> **参考解答（几何方法）**',
                        '> ### 参考答案：设 $x=0$', '> **参考解答（原册标注：补写解答）',
                        '> ### **参考解答（原册标注：补写解答）'):
            with self.subTest(heading=heading):
                self.assertEqual(self.clean(heading + '\n')[0], heading + '\n')
                self.assertTrue(guard.violations(heading + '\n'))

    def test_grading_and_item_heading_only(self):
        body = '> **原册批改：部分正确**\n> **逐小问记录（原整理数据）**\n> - (1)：正确（§7.1）。\n> - (2)：成立（当 $n>0$ 时）。\n> **参考答案**\n> $f(x)$（§7.1）。\n'
        expected = body.replace('原册批改', '批改').replace('逐小问记录（原整理数据）', '逐小问记录').replace('正确（§7.1）', '正确')
        self.assertEqual(self.clean(body)[0], expected)

    def test_section_suffix_ascii_and_multiple_sections(self):
        body = '> **逐小问记录（原册）**\n> - 整题：正确（§1.1、§1.2）.\n> - (2)：正确（§1.1，需 n 为正）。\n'
        cleaned, _ = self.clean(body)
        self.assertIn('正确.', cleaned)
        self.assertIn('（§1.1，需 n 为正）', cleaned)

    def test_process_prefix_retains_following_math(self):
        for prefix in ('补写解答。', '原答案中文翻译。', '**补写解答。**'):
            body = '> ### 参考答案\n> ' + prefix + '令 $x=1$，则 $x^2=1$。\n'
            self.assertEqual(self.clean(body)[0], '> ### 参考答案\n> 令 $x=1$，则 $x^2=1$。\n')
        original = '## 我的解答\n补写解答。原稿写了 $1=2$。\n'
        self.assertEqual(self.clean(original)[0], original)

    def test_empty_process_line_removed(self):
        self.assertEqual(self.clean('> ### 参考答案\n> **补写解答。**\n> $x$\n')[0], '> ### 参考答案\n> $x$\n')

    def test_no_answer_placeholders_only_whole_known_lines_in_my_answer(self):
        for phrase in ('本份习题课未提供可对应的手写作业。', '未找到对应手写作答。',
                       '未提供对应的个人手写解答。', '本批6页手稿未见本题作答。',
                       '题单布置本题，5页手稿均未见对应作答。',
                       '未找到对应手写作答。文件名为“第六周”的手写稿实际对应题单（五），本题不据该文件判定漏做。'):
            self.assertEqual(self.clean('## 我的解答\n' + phrase + '\n')[0], '## 我的解答\n')
        body = '## 我的解答\n原稿未找到$(n!)^{-1/n}$的计算。\n> [!solution]- 参考解答与批改\n> 未找到对应手写作答。\n'
        self.assertEqual(self.clean(body)[0], body)

    def test_source_span_removed_without_losing_concrete_correction(self):
        body = '> ### 参考答案\n> **原答案来源：answers\\_07，PDF第1,2页。** 原答案的 $A_n$ 应为 $a_n$。\n'
        cleaned, actions = self.clean(body)
        self.assertEqual(cleaned, '> ### 参考答案\n> 原答案的 $A_n$ 应为 $a_n$。\n')
        self.assertEqual(len(actions), 1)

    def test_source_span_with_correction_is_manual(self):
        body = '> **原答案来源：PDF第2页，$A_n$ 应为 $a_n$。**\n'
        self.assertEqual(self.clean(body)[0], body)
        self.assertEqual(guard.violations(body)[0]['action'], 'manual_review')

    def test_source_page_prefix_retains_math_and_uncertain_parentheses(self):
        body = '> ### 参考答案\n> （原答案第5页。）令 $x=0$。\n> （原答案第6页；$A_n$ 应为 $a_n$。）\n'
        cleaned, actions = self.clean(body)
        self.assertEqual(cleaned, body.replace('（原答案第5页。）', ''))
        self.assertTrue(any(a['action'] == 'manual_review' for a in actions))

    def test_protected_frontmatter_and_original_handwritten_errors(self):
        body = '---\nsource: "' + TRANSCRIPT + '"\nmastery: 3\nstar: true\n---\n'
        body += '## 我的解答\n（“无理数”的“无”被涂去，上方改写“有”。）\n'
        body += '$$\n1=2\n$$\n（上式左端似为 $1$。）\n'
        body += '> [!remark]+ 识读疑点\n> 原文 $A_n$，应为 $a_n$。\n'
        self.assertEqual(self.clean(body), (body, []))

    def test_problem_hints_and_conditions_protected(self):
        body = '> [!exercise] 题目\n> ' + TRANSCRIPT + '\n> 提示：以下用（反证法）。\n'
        self.assertEqual(self.clean(body), (body, []))

    def test_fences_math_inline_code_comments_and_indentation(self):
        for block in (
            '```markdown\n' + TRANSCRIPT + '\n```\n',
            '> ~~~~\n> [!remark]+ 归类与关联\n> ~~~~\n',
            '$$\n' + TRANSCRIPT + '\n$$\n',
            '$\n' + TRANSCRIPT + '\n$\n',
            '\\[\n' + TRANSCRIPT + '\n\\]\n',
            '`' + TRANSCRIPT + '`\n',
            '<!--\n' + TRANSCRIPT + '\n-->\n',
            '    ' + TRANSCRIPT + '\n',
        ):
            with self.subTest(block=block):
                self.assertEqual(self.clean(block), (block, []))

    def test_unclosed_blocks_conservative_and_reported(self):
        for opener in ('```\n', '> ```\n', '$$\n', '`\n', '<!--\n', '---\nsource: x\n'):
            body = opener + TRANSCRIPT + '\n'
            with self.subTest(opener=opener):
                cleaned, actions = self.clean(body)
                self.assertEqual(cleaned, body)
                self.assertTrue(any(a['rule'] == 'unsupported_block' for a in actions))

    def test_no_blanket_strip_of_yixia_or_parentheticals(self):
        body = '以下证明收敛（使用单调性）。\n以下照录题目中的提示：先取 $n>1$。\n'
        body += '> [!solution]- 参考解答与批改\n> 以下求导（当 $x>0$ 时）。\n'
        self.assertEqual(self.clean(body), (body, []))

    def test_crlf_and_no_terminal_newline_preserved(self):
        body = '---\r\ntype: 作业\r\n---\r\n## 我的解答\r\n' + TRANSCRIPT + '\r\n$x=2$'
        self.assertEqual(self.clean(body)[0], body.replace(TRANSCRIPT + '\r\n', ''))


class CLITests(unittest.TestCase):
    def invoke(self, args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = guard.main(args)
        return code, json.loads(output.getvalue())

    def test_explicit_file_is_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '作业.md'
            original = ('---\ntype: 作业\n---\n' + TRANSCRIPT + '\n').encode('utf-8')
            path.write_bytes(original)
            before = path.stat().st_mtime_ns
            code, report = self.invoke([str(path), '--json'])
            self.assertEqual(code, 1)
            self.assertEqual(report['summary']['files_with_violations'], 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(path.stat().st_mtime_ns, before)

    def test_index_is_inventory_current_type_and_content_are_parsed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'current.md').write_text('---\ntype: "作业"\n---\n' + TRANSCRIPT, encoding='utf-8')
            (root / 'old.md').write_text('---\ntype: 目录\n---\n' + TRANSCRIPT, encoding='utf-8')
            index = root / 'index.json'
            original = json.dumps({'entries': [
                {'path': 'current.md', 'type': '笔记', 'body': 'stale'},
                {'path': 'old.md', 'type': '作业'},
            ]})
            index.write_text(original, encoding='utf-8')
            code, report = self.invoke(['--vault', str(root), '--index', str(index)])
            self.assertEqual(code, 1)
            self.assertEqual(report['summary']['files_checked'], 1)
            self.assertEqual(index.read_text(encoding='utf-8'), original)

    def test_directory_reads_current_homework_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, kind in [('hw.md', '作业'), ('note.md', '笔记')]:
                (root / name).write_text(f'---\ntype: {kind}\n---\n' + TRANSCRIPT, encoding='utf-8')
            code, report = self.invoke([str(root)])
            self.assertEqual(code, 1)
            self.assertEqual(report['summary']['files_checked'], 1)

    def test_clean_file_and_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'note.md'
            path.write_text('## 我的解答\n$x=1$\n', encoding='utf-8')
            self.assertEqual(self.invoke([str(path)])[0], 0)
            code, report = self.invoke([str(path.with_name('missing.md'))])
            self.assertEqual(code, 2)
            self.assertTrue(report['errors'])

    def test_relative_path_rejected_as_json_error(self):
        code, report = self.invoke(['relative.md'])
        self.assertEqual(code, 2)
        self.assertTrue(report['errors'])

    def test_index_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = root / 'index.json'
            index.write_text(json.dumps({'entries': [{'path': '../outside.md'}]}), encoding='utf-8')
            code, report = self.invoke(['--vault', str(root), '--index', str(index)])
            self.assertEqual(code, 2)
            self.assertTrue(report['errors'])


if __name__ == '__main__':
    unittest.main()
