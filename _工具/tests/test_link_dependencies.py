"""Existing dependency materialization must preserve original text and user fields."""
import sys
import tempfile
import unittest
import hashlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import link_dependencies as ld


class DependencyLinkTests(unittest.TestCase):
    def test_insert_first_plain_mention_only(self):
        old='---\ntype: 定理\n---\n> [!proof]+ 证明\n> 由确界原理可得。再次用确界原理。\n'
        new,hit=ld.insert_mention(old,['确界原理'],'定理 确界原理')
        self.assertEqual(new.count('[[定理 确界原理|确界原理]]'),1)
        self.assertTrue(hit)
        self.assertEqual(ld.visible_text(old),ld.visible_text(new))

    def test_formula_code_yaml_existing_link_and_titles_are_protected(self):
        old='---\nsummary: 确界原理\n---\n# 确界原理\n> [!theorem] 确界原理\n> $\\text{确界原理}$\n> $$\\text{确界原理}$$\n`确界原理`\n```text\n确界原理\n```\n[[其他|确界原理]]\n[确界原理](a.md)\n<!-- 确界原理 -->\n'
        new,hit=ld.insert_mention(old,['确界原理'],'定理 确界原理')
        self.assertEqual(new,old)
        self.assertFalse(hit)

    def test_inline_quotes_do_not_change_formula(self):
        old='> 由Cauchy不等式得 $a^2+b^2\\ge2ab$。\n'
        new,hit=ld.insert_mention(old,['Cauchy不等式'],'定理 Cauchy不等式')
        self.assertEqual(ld.math_tokens(new),ld.math_tokens(old))
        self.assertTrue(hit)

    def test_latin_word_boundaries(self):
        text='The refinement is unrelated. rank is mentioned.'
        new,hit=ld.insert_mention(text,['refine'],'定义 refine')
        self.assertFalse(hit)
        self.assertEqual(text,new)

    def test_longer_different_concept_is_not_partially_linked(self):
        text='两个道路连通分支。'
        new,hit=ld.insert_mention(text,['连通分支'],'定义 连通分支',blocked_terms=['道路连通分支'])
        self.assertFalse(hit);self.assertEqual(new,text)

    def test_earliest_real_mention_beats_alphabetical_alias(self):
        text='绝对收敛级数。后文提到条件收敛。'
        new,hit=ld.insert_mention(text,['条件收敛','绝对收敛'],'定义 绝对收敛与条件收敛')
        self.assertTrue(new.startswith('[[定义 绝对收敛与条件收敛|绝对收敛]]'))

    def test_reference_style_links_are_protected(self):
        text='[确界原理][source]\n[source]: note.md\n'
        self.assertEqual(ld.insert_mention(text,['确界原理'],'定理 确界原理'),(text,False))

    def test_unclosed_fence_is_not_followed_by_hidden_navigation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            with (root/source).open('a',encoding='utf-8') as f:f.write('\n```text\n未关闭的代码')
            live['notes'][0]['sha256']=hashlib.sha256((root/source).read_bytes()).hexdigest()
            with self.assertRaises(ValueError):ld.build_plan(root,live)

    def test_code_dollar_does_not_shift_math_mask(self):
        old='标记 `$`，公式 $\\text{确界原理}$。'
        self.assertEqual(ld.insert_mention(old,['确界原理'],'定理 确界原理'),(old,False))

    def test_multiline_inline_code_and_long_fence(self):
        for old in ['`多行\n确界原理`', '````text\n```\n确界原理\n````\n']:
            self.assertEqual(ld.insert_mention(old,['确界原理'],'定理 确界原理'),(old,False))

    def test_pipe_less_table_row_gets_escaped_alias(self):
        text='术语 | 说明\n--- | ---\n确界原理 | 内容\n'
        new,hit=ld.insert_mention(text,['确界原理'],'定理 确界原理')
        self.assertTrue(hit);self.assertIn('[[定理 确界原理\\|确界原理]]',new)

    def test_fallback_is_folded_and_separates_courses(self):
        ds=[{'path':'01 分析/01 数学分析1/定义 极限.md','file':'定义 极限','label':'极限'},
            {'path':'04 拓扑/01 拓扑学/定义 闭包.md','file':'定义 闭包','label':'闭包'}]
        block=ld.navigation_block('01 分析/01 数学分析1/定理 A.md',ds)
        self.assertEqual(block.splitlines()[0], '> [!note]- 前置条目')
        self.assertNotIn('dependency-navigation:', block)
        self.assertNotIn('<!--', block)
        self.assertIn('本课程',block)
        self.assertIn('拓扑学',block)
        self.assertNotIn('$',block)

    def test_legacy_marked_block_is_removable(self):
        text='原文\n\n'+ld.START+'\n> [!note]- 前置条目\n'+ld.END
        self.assertEqual(ld.strip_navigation(text).strip(),'原文')

    def test_markerless_navigation_remains_protected_source_content(self):
        text='原文\n\n> [!note]- 前置条目\n> 用户说明 $x$。\n'
        self.assertEqual(ld.strip_navigation(text), text)
        self.assertEqual(ld.math_tokens(text), ['$x$'])

    def test_existing_markerless_navigation_requires_explicit_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            p=root/source
            p.write_text(p.read_text(encoding='utf-8')+'\n> [!note]- 前置条目\n',encoding='utf-8',newline='\n')
            live['notes'][0]['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'refresh block explicitly'):
                ld.build_plan(root,live)

    def test_malformed_generated_block_is_rejected(self):
        with self.assertRaises(ValueError):ld.strip_navigation('原文\n'+ld.START+'\n未结束')

    def test_ambiguous_names_are_not_inline_candidates(self):
        entries=[{'path':'a','file':'定义 紧集','fm':{'name':'紧集','aliases':['compact set']}},
                 {'path':'b','file':'定义 紧致集','fm':{'name':'紧致集','aliases':['compact set']}}]
        labels=ld.unique_labels(entries)
        self.assertNotIn('compact set',labels['a'])
        self.assertNotIn('compact set',labels['b'])

    def fixture(self,root):
        source='01 分析/01 数学分析1/作业/作业 A.md';dest='04 拓扑/01 拓扑学/定义 紧致空间.md'
        text='---\ntype: 作业\nstatus: 待审\nmastery: 2\nstar: true\ndepends_on: ["[[定义 紧致空间]]"]\n---\n> [!exercise] 作业\n> 请证明给定结论。\n\n## 我的解答\n\n> [!solution]- 参考解答\n> 内容暂略。\n'
        p=root/source;p.parent.mkdir(parents=True);p.write_text(text,encoding='utf-8',newline='\n')
        q=root/dest;q.parent.mkdir(parents=True);q.write_text('---\ntype: 定义\nstatus: 待审\n---\n定义正文\n',encoding='utf-8',newline='\n')
        return source,dest,{'notes':[{'path':source,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'fm':{'type':'作业','status':'待审','name':'A'},'links':[{'kind':'dependency','target':dest,'link':'定义 紧致空间','line':None}]},
            {'path':dest,'sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'fm':{'type':'定义','status':'待审','name':'紧致空间'},'links':[]}]}

    def test_plan_and_apply_preserve_source_and_are_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root);old=(root/source).read_text(encoding='utf-8')
            plan=ld.build_plan(root,live)
            self.assertEqual(len(plan['changes']),1)
            ld.apply_plan(root,plan)
            new=(root/source).read_text(encoding='utf-8')
            expected=ld.navigation_block(source,[{'path':dest,'file':'定义 紧致空间','label':'紧致空间'}])
            self.assertEqual(new,old.rstrip()+'\n\n'+expected)
            self.assertEqual(ld.math_tokens(old),ld.math_tokens(new))
            self.assertIn('mastery: 2\nstar: true',new)
            self.assertIn('[!solution]-',new)
            lines=new.splitlines();line=next(i+1 for i,s in enumerate(lines) if '[[定义 紧致空间|' in s)
            live['notes'][0]['links'].append({'kind':'body','target':dest,'link':'定义 紧致空间','line':line})
            live['notes'][0]['sha256']=hashlib.sha256((root/source).read_bytes()).hexdigest()
            self.assertFalse(ld.build_plan(root,live)['changes'])

    def test_body_already_linked_is_not_duplicated(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            with (root/source).open('a',encoding='utf-8') as f:f.write('\n参照[[定义 紧致空间]]。\n')
            live['notes'][0]['links'].append({'kind':'body','target':dest,'link':'定义 紧致空间','line':15})
            live['notes'][0]['sha256']=hashlib.sha256((root/source).read_bytes()).hexdigest()
            self.assertFalse(ld.build_plan(root,live)['changes'])

    def test_unresolved_dependency_is_not_invented(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            live['notes'][0]['links'][0]['target']=None
            live['notes'][0]['links'][0]['link']='?未知'
            p=ld.build_plan(root,live)
            self.assertFalse(p['changes']);self.assertEqual(len(p['skipped']),1)

    def test_concurrent_edit_aborts_before_any_write(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root);plan=ld.build_plan(root,live)
            with (root/source).open('a',encoding='utf-8') as f:f.write('用户新写的内容')
            with self.assertRaises(RuntimeError):ld.apply_plan(root,plan)
            self.assertTrue((root/source).read_text(encoding='utf-8').endswith('用户新写的内容'))

    def test_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):ld.safe_path(Path(d),'../outside.md')

    def test_offline_writer_refuses_the_live_vault(self):
        with self.assertRaisesRegex(RuntimeError,'Obsidian'):
            ld.apply_plan(Path(ld.__file__).resolve().parent.parent,{'changes':[]})

    def test_stale_capture_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            plan=ld.build_plan(root,live);ld.apply_plan(root,plan)
            with self.assertRaisesRegex(ValueError,'snapshot'):ld.build_plan(root,live)

    def test_written_plan_uses_lf_even_for_crlf_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source,dest,live=self.fixture(root)
            p=root/source;p.write_bytes(p.read_bytes().replace(b'\n',b'\r\n'))
            live['notes'][0]['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
            plan=ld.build_plan(root,live)
            self.assertNotIn('\r',plan['changes'][0]['after'])


if __name__=='__main__':unittest.main()
