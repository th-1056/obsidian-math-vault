"""只读索引审查：范围、索引差异、关系分层及报告安全。"""
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import contextlib
import io
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit_links as audit


class AuditTests(unittest.TestCase):
    def test_scope_excludes_generated_reports_and_archives(self):
        for path in ['01 分析/01 数学分析1/定义 A.md', '_问题本/问答.md',
                     '_记录/考试记录.md', '主页.md']:
            self.assertTrue(audit.in_scope(path), path)
        for path in ['.trash/定义 A.md', '_导出/定义 A.md', '_模板/定义.md',
                     '_记录/索引审查/报告.md', 'CLAUDE.md', 'AGENTS.md',
                     '01 分析/.cache/笔记.md', '_附件/a.md']:
            self.assertFalse(audit.in_scope(path), path)

    def test_course_works_with_optional_part_layer(self):
        self.assertEqual(audit.course_of('05 方程/01 常微分方程/01 第一部分 经典理论/02 章/定义 A.md'),
                         '05 方程/01 常微分方程')
        self.assertIsNone(audit.course_of('_问题本/问题.md'))

    def test_context_includes_title_and_excludes_remark(self):
        text = '---\ntype: 定理\n---\n> [!theorem] 参照 A\n> 内容\n\n> [!remark]+ 备注\n> 参照 B'
        self.assertEqual(audit.callout_at(text, 4), 'theorem')
        self.assertEqual(audit.callout_at(text, 5), 'theorem')
        self.assertEqual(audit.callout_at(text, 8), 'remark')
        self.assertEqual(audit.callout_at(text, 6), '')

    def test_cycles_and_no_cycle(self):
        self.assertEqual(audit.strong_components({'a': {'b'}, 'b': {'a', 'c'}, 'c': set()}), [['a', 'b']])
        self.assertEqual(audit.strong_components({'a': {'b'}, 'b': set()}), [])
        self.assertEqual(audit.strong_components({'a': {'a'}}), [['a']])

    def test_deep_graph_is_iterative(self):
        graph = {str(i): {str(i+1)} for i in range(2000)}
        self.assertEqual(audit.strong_components(graph), [])

    def test_table_escaping(self):
        escaped = audit.cell('a|b\nc[[?x]]')
        self.assertNotIn('[[?x]]', escaped)
        self.assertNotIn('\n', escaped)
        self.assertIn('&#124;', escaped)

    def test_wikilink_alias_pipe_is_escaped_inside_tables(self):
        self.assertEqual(audit.wiki('a/b.md', '名称', table=True), '[[a/b.md\\|名称]]')
        self.assertEqual(audit.wiki('a/b.md', '名称'), '[[a/b.md|名称]]')

    def test_cli_code_avoids_nested_double_quotes(self):
        code = audit.capture_code(Path('D:/含空格 空格/脚本.js'))
        self.assertNotIn('"', code)
        self.assertIn('base64', code)
        self.assertIn('delete require.cache', code)
        self.assertNotIn('await', code)

    def make_fixture(self, root):
        paths = ['01 分析/01 数学分析1/定理 A.md', '04 拓扑/01 拓扑学/定义 B.md']
        bodies = ['---\ntype: 定理\n---\n> [!theorem] A\n> [[定义 B]]\n\n> [!remark]+ 备注\n> [[定义 B]]',
                  '---\ntype: 定义\n---\n> [!definition] B\n> 内容']
        notes = []
        for path, body, typ in zip(paths, bodies, ['定理', '定义']):
            f = root / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body, encoding='utf-8', newline='\n')
            notes.append({'path': path, 'sha256': hashlib.sha256(f.read_bytes()).hexdigest(),
                          'fm': {'type': typ, 'name': Path(path).stem, 'source': '自编',
                                 'status': '待审', 'order': 10, 'depends_on': [], 'aliases': []},
                          'links': [], 'cachePresent': True, 'cacheMismatches': []})
        notes[0]['links'] = [dict(link='定义 B', target=paths[1], kind='body', line=5,
                                 anchor='', anchorStatus='none', original='[[定义 B]]'),
                             dict(link='定义 B', target=paths[1], kind='body', line=8,
                                 anchor='', anchorStatus='none', original='[[定义 B]]')]
        live = {'notes': notes, 'files': paths, 'dataview': [{'path': n['path'], 'type': n['fm']['type']} for n in notes]}
        return paths, live

    def run_fixture(self, change=None, index=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            paths, live = self.make_fixture(root)
            if change:
                change(paths, live)
            before = {p: (root / p).read_bytes() for p in paths}
            result = audit.analyze(root, live, index or {'count': 0, 'entries': []})
            self.assertEqual(before, {p: (root / p).read_bytes() for p in paths})
            return result

    def test_missing_index_entries_and_read_only(self):
        r = self.run_fixture()
        self.assertEqual(sum(i['kind'] == '索引漏收' for i in r['issues']), 2)

    def test_core_link_missing_dependency_is_candidate_once(self):
        r = self.run_fixture()
        issues = [i for i in r['issues'] if i['kind'] == '核心引用未入依赖']
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]['level'], '候选')

    def test_remark_does_not_become_dependency(self):
        def change(paths, live):
            live['notes'][0]['links'] = live['notes'][0]['links'][1:]
        r = self.run_fixture(change)
        self.assertFalse(any(i['kind'] == '核心引用未入依赖' for i in r['issues']))
        self.assertEqual(r['pairs'][0]['dep_ab'], 0)
        self.assertEqual(r['pairs'][0]['body_ab'], 1)

    def test_resolved_targets_deduplicate_alias_and_repeat(self):
        def change(paths, live):
            live['notes'][0]['links'].append(dict(link='04 拓扑/01 拓扑学/定义 B', target=paths[1],
                kind='dependency', line=None, anchor='', anchorStatus='none', original='[[定义 B]]'))
        r = self.run_fixture(change)
        self.assertEqual(r['pairs'][0]['dep_ab'], 1)
        self.assertEqual(r['pairs'][0]['body_ab'], 1)
        self.assertFalse(any(i['kind'] == '核心引用未入依赖' for i in r['issues']))

    def test_placeholder_and_unresolved_are_separate(self):
        def change(paths, live):
            live['notes'][0]['links'] = [dict(link='?未知', target=None, kind='body', line=5),
                                        dict(link='不存在', target=None, kind='body', line=8)]
        r = self.run_fixture(change)
        self.assertEqual(sum(i['kind'] == '占位链接' for i in r['issues']), 1)
        self.assertEqual(sum(i['kind'] == '无法解析链接' for i in r['issues']), 1)

    def test_isolation_means_no_incoming_or_outgoing_knowledge_links(self):
        r = self.run_fixture()
        self.assertEqual(r['summary']['isolated_entries'], 0)
        def change(paths, live):
            live['notes'][0]['links'] = []
        self.assertEqual(self.run_fixture(change)['summary']['isolated_entries'], 2)

    def test_missing_cache_is_not_clean_result(self):
        def change(paths, live):
            live['notes'][0]['cachePresent'] = False
        self.assertTrue(any(i['kind'] == 'Obsidian缓存缺失' for i in self.run_fixture(change)['issues']))

    def test_anchor_candidates_do_not_claim_proven_broken(self):
        def change(paths, live):
            live['notes'][0]['links'][0]['anchorStatus'] = 'needs-review'
            live['notes'][0]['links'][0]['anchor'] = '#未知标题'
        issues = [i for i in self.run_fixture(change)['issues'] if i['kind'] == '锚点待核对']
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]['level'], '候选')

    def test_changed_source_is_reported(self):
        def change(paths, live):
            live['notes'][0]['sha256'] = 'stale'
        self.assertTrue(any(i['kind'] == '采集期间文件变化' for i in self.run_fixture(change)['issues']))

    def test_invalid_yaml_keeps_disk_entry_in_denominator(self):
        def change(paths, live):
            live['notes'][0]['fm'] = {}
            live['notes'][0]['sourceFm'] = None
            live['notes'][0]['yamlError'] = 'invalid flow collection'
            live['dataview'][0]['type'] = None
        r = self.run_fixture(change)
        self.assertEqual(r['summary']['knowledge_entries'], 2)
        self.assertEqual(r['summary']['app_recognized_entries'], 1)
        self.assertEqual(sum(i['kind'] == 'YAML属性解析失败' for i in r['issues']), 1)
        self.assertEqual(sum(i['kind'] == '动态目录漏收' for i in r['issues']), 1)
        self.assertFalse(any(i['kind'] == '核心引用未入依赖' for i in r['issues']))

    def test_disk_metadata_overrules_stale_app_metadata(self):
        def change(paths, live):
            live['notes'][0]['sourceFm'] = dict(live['notes'][0]['fm'], name='新版名称')
        r = self.run_fixture(change)
        self.assertTrue(any(i['kind'] == '应用属性缓存不一致' for i in r['issues']))

    def test_report_render_is_repeatable_and_preserves_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            paths, live = self.make_fixture(root)
            before = {p: (root / p).read_bytes() for p in paths}
            run = root / audit.AUDIT_REL / 'test-run'
            run.mkdir(parents=True)
            a = audit.analyze(root, live, {'count':0,'entries':[]})
            a['pilot'] = {'primary':[paths[0]],'supporting':[paths[1]]}
            audit.write_text(run / '执行摘要.md', '测试摘要')
            audit.render_reports(root,run,a,{'git_head':'test'},live)
            first = (run / '总报告.md').read_bytes()
            audit.render_reports(root,run,a,{'git_head':'test'},live)
            self.assertEqual(first,(run / '总报告.md').read_bytes())
            self.assertEqual(before,{p:(root/p).read_bytes() for p in paths})
            self.assertTrue((run/'跨课程关系.md').is_file())

    def test_cli_run_and_reanalysis_use_only_report_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            paths,live=self.make_fixture(root)
            (root/'_工具').mkdir()
            audit.write_json(root/'_工具/索引.json',{'count':0,'entries':[]})
            before=audit.manifest(root)
            with patch.object(audit,'ROOT',root), patch.object(audit,'capture_live',return_value=live), \
                 patch.object(audit.subprocess,'check_output',return_value='test-head'), \
                 patch.object(sys,'argv',['audit_links.py','run']), contextlib.redirect_stdout(io.StringIO()) as out:
                audit.main()
            run=Path(json.loads(out.getvalue())['run'])
            audit.write_json(run/'semantic-pilot.json',{'primary':[paths[0]],'supporting':[paths[1]],'cases':[]})
            with patch.object(audit,'ROOT',root), patch.object(audit,'capture_live',return_value=live), \
                 patch.object(sys,'argv',['audit_links.py','analyze','--run-dir',str(run),'--refresh-live']), \
                 contextlib.redirect_stdout(io.StringIO()):
                audit.main()
            self.assertEqual(before,audit.manifest(root))
            result=json.loads((run/'audit.json').read_text(encoding='utf-8'))
            self.assertIn('定点试审',result['coverage'][0]['semantic'])

    def test_cli_rejects_output_outside_audit_directory(self):
        with patch.object(sys,'argv',['audit_links.py','analyze','--run-dir','relative']):
            with self.assertRaisesRegex(ValueError,'absolute'): audit.main()
        with patch.object(sys,'argv',['audit_links.py','analyze','--run-dir',str(Path(__file__).resolve().parent)]):
            with self.assertRaisesRegex(ValueError,'inside audit'): audit.main()

    def test_live_capture_failure_is_not_reported_as_success(self):
        with patch.object(audit.shutil,'which',return_value=None):
            with self.assertRaisesRegex(RuntimeError,'unavailable'): audit.capture_live(Path('D:/vault'))
        with patch.object(audit.shutil,'which',return_value='obsidian'), \
             patch.object(audit.subprocess,'run',return_value=type('R',(),dict(returncode=0,stdout='Error: bad',stderr=''))()):
            with self.assertRaisesRegex(RuntimeError,'failed'): audit.capture_live(Path('D:/vault'))


if __name__ == '__main__':
    unittest.main()
