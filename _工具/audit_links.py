"""只读审查课程索引及关系；仅在 _记录/索引审查/ 下生成报告。

python -B <absolute>/audit_links.py run
python -B <absolute>/audit_links.py analyze --run-dir <absolute run directory>

依赖 Obsidian CLI、已运行的同名仓库及现有 .tools/node_modules/js-yaml。
不会调用 index.py/lint.py 的 main，
不会修改课程笔记、索引、用户属性，也不会把语义候选自动写成依赖。
"""
from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from index import parse_frontmatter

ROOT = Path(__file__).resolve().parent.parent
AUDIT_REL = '_记录/索引审查'
TYPES = {'定义', '定理', '命题', '引理', '推论', '例题', '作业', '笔记'}
CORE = {'definition', 'theorem', 'proposition', 'lemma', 'corollary', 'example', 'exercise', 'proof', 'solution'}
FIELDS = ['type', 'id', 'order', 'name', 'aliases', 'summary', 'intuition', 'depends_on', 'source',
          'status', 'mastery', 'last_review', 'hw_status']
INFRA = ['_工具/索引.json', '_工具/index.py', '_工具/lint.py', '_模板/脚本/目录/view.js', 'CLAUDE.md', 'AGENTS.md']


def in_scope(path: str) -> bool:
    parts = path.split('/')
    return (path.endswith('.md') and not any(p.startswith('.') for p in parts)
            and path not in {'CLAUDE.md', 'AGENTS.md', 'GEMINI.md', 'README.md'}
            and not path.startswith(AUDIT_REL + '/')
            and (len(parts) == 1 or bool(re.match(r'^\d{2} ', parts[0])) or parts[0] in {'_记录', '_问题本'}))


def course_of(path: str) -> str | None:
    p = path.split('/')
    return '/'.join(p[:2]) if len(p) >= 3 and re.match(r'^\d{2} ', p[0]) and re.match(r'^\d{2} ', p[1]) else None


def source_paths(root: Path):
    for p in sorted(root.iterdir()):
        if p.is_file() and in_scope(p.name):
            yield p
        elif p.is_dir() and (re.match(r'^\d{2} ', p.name) or p.name in {'_记录', '_问题本'}):
            for directory, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.') and
                                 (Path(directory) / d).relative_to(root).as_posix() != AUDIT_REL)
                for name in sorted(files):
                    f = Path(directory) / name
                    if in_scope(f.relative_to(root).as_posix()):
                        yield f


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root: Path) -> dict:
    paths = list(source_paths(root)) + [root / p for p in INFRA if (root / p).is_file()]
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(set(paths))}


def callout_at(text: str, line: int | None) -> str:
    if not line:
        return ''
    kind = ''
    for row in text.splitlines()[:line]:
        m = re.match(r'^>\s*\[!(\w+)\]', row)
        if m:
            kind = m[1].lower()
        elif not row.startswith('>'):
            kind = ''
    return kind


def strong_components(graph: dict) -> list[list[str]]:
    """Iterative Kosaraju: return cyclic SCCs, without asserting proof circularity."""
    vertices = set(graph) | {t for ts in graph.values() for t in ts}
    seen, order = set(), []
    for v in sorted(vertices):
        if v in seen:
            continue
        stack = [(v, False)]
        while stack:
            v, done = stack.pop()
            if done:
                order.append(v)
            elif v not in seen:
                seen.add(v)
                stack.append((v, True))
                stack.extend((w, False) for w in sorted(graph.get(v, ()), reverse=True) if w not in seen)
    rev = defaultdict(set)
    for a, bs in graph.items():
        for b in bs:
            rev[b].add(a)
    seen, result = set(), []
    for v in reversed(order):
        if v in seen:
            continue
        stack, component = [v], []
        seen.add(v)
        while stack:
            w = stack.pop()
            component.append(w)
            for u in rev[w] - seen:
                seen.add(u)
                stack.append(u)
        if len(component) > 1 or v in graph.get(v, set()):
            result.append(sorted(component))
    return sorted(result)


def cell(value) -> str:
    # Do not generate live broken links when quoting evidence in audit reports.
    return str(value).replace('&', '&amp;').replace('|', '&#124;').replace('\n', ' ').replace('\r', '').replace('[[', '［［').replace(']]', '］］')


def wiki(path: str, label: str | None = None, table: bool = False) -> str:
    separator = '\\|' if table else '|'
    return '[[' + path + separator + (label or Path(path).stem).replace('|', ' ') + ']]'


def analyze(root: Path, live: dict, index: dict) -> dict:
    texts = {p.relative_to(root).as_posix(): p.read_text(encoding='utf-8-sig') for p in source_paths(root)}
    notes = {}
    for raw in live['notes']:
        p = raw['path']
        try:
            hinted, _ = parse_frontmatter(texts.get(p, ''))
        except ValueError:
            match = re.search(r'^type:\s*[\"\']?([^\s\"\']+)', texts.get(p, ''), re.M)
            hinted = {'type':match[1]} if match else {}
        fm = raw.get('sourceFm', raw['fm'])
        # Even invalid YAML must remain in the disk-entry denominator. The legacy
        # parser is used only as an intention hint for those invalid documents.
        notes[p] = dict(raw, appFm=raw['fm'], fm=fm if fm is not None else hinted)
    entries = {p: n for p, n in notes.items() if course_of(p) and n['fm'].get('type') in TYPES}
    courses = sorted({course_of(p) for p in texts if course_of(p)})
    issues, graph, edges = [], defaultdict(set), set()

    def issue(level, kind, p, detail, target=None, line=None):
        issues.append(dict(level=level, kind=kind, path=p, course=course_of(p), line=line, detail=str(detail), target=target))

    for p in sorted(texts.keys() - notes.keys()):
        issue('错误', 'Obsidian漏收文件', p, '磁盘存在，应用未返回此笔记')
    for p in sorted(notes.keys() - texts.keys()):
        issue('错误', 'Obsidian残留文件', p, '应用返回的笔记在磁盘清单中不存在')
    for p, n in notes.items():
        if p not in texts:
            continue
        if sha(root / p) != n['sha256']:
            issue('错误', '采集期间文件变化', p, '当前文件与应用采集时的 SHA256 不同')
        if not n['cachePresent']:
            issue('错误', 'Obsidian缓存缺失', p, '无法完成此笔记的链接审查')
        for mismatch in n.get('cacheMismatches', []):
            issue('错误', '链接缓存与正文不一致', p, mismatch['link'], line=mismatch.get('line'))
        fm = n['fm']
        if n.get('yamlError'):
            issue('错误', 'YAML属性解析失败', p, n['yamlError'])
        elif course_of(p) and Path(p).stem != Path(p).parent.name and fm.get('type') not in TYPES | {'目录'}:
            issue('错误', '条目类型未识别', p, f"type={fm.get('type')!r}")
        if p in entries and not n.get('yamlError'):
            cache_diff = [k for k in FIELDS if normalized(fm.get(k), k) != normalized(n['appFm'].get(k), k)]
            if cache_diff:
                issue('错误', '应用属性缓存不一致', p, ', '.join(cache_diff))
            for field in ('name', 'source', 'status'):
                if not fm.get(field):
                    issue('错误', '缺必需字段', p, field)
            for field in ('aliases', 'depends_on'):
                if fm.get(field) is not None and not isinstance(fm[field], list):
                    issue('错误', '列表属性格式异常', p, field)
            if not isinstance(fm.get('order'), (int, float)) or isinstance(fm.get('order'), bool):
                issue('提示', '缺排序属性', p, '目录排序回退到编号或文件名')
            # Compare the indexer's simple YAML parser with Obsidian's actual parser.
            parsed, _ = parse_frontmatter(texts[p])
            differences = [k for k in FIELDS if normalized(parsed.get(k), k) != normalized(fm.get(k), k)]
            if differences:
                issue('候选', '索引解析与应用属性差异', p, ', '.join(differences))
        for l in n['links']:
            if l.get('external'):
                continue
            if l['link'].startswith('?'):
                issue('待补', '占位链接', p, l['link'], line=l.get('line'))
            elif not l.get('target'):
                issue('错误', '无法解析链接', p, l['link'], line=l.get('line'))
            elif l.get('anchorStatus') in {'needs-review', 'cache-missing'}:
                issue('候选', '锚点待核对', p, l['link'], l['target'], l.get('line'))
            if p in entries and l.get('target') in entries:
                kind = 'dependency' if l['kind'] == 'dependency' else 'body' if l['kind'] == 'body' else 'other'
                edges.add((p, l['target'], kind))
                if kind == 'dependency':
                    graph[p].add(l['target'])

    directories = []
    for area in sorted(root.iterdir()):
        if area.is_dir() and re.match(r'^\d{2} ', area.name):
            for directory, dirs, _ in os.walk(area):
                dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
                directories.append(Path(directory))
    for d in directories:
        rel = d.relative_to(root).as_posix()
        home = rel + '/' + d.name + '.md'
        if home not in texts:
            issue('错误', '缺文件夹首页', home, rel)
        elif notes.get(home, {}).get('fm', {}).get('type') != '目录':
            issue('错误', '首页类型异常', home, '预期 type: 目录')
        elif not re.search(r'dv\.view\([\"\']_模板/脚本/目录[\"\']\)', texts[home]):
            issue('错误', '首页目录脚本缺失', home, '未找到标准目录视图调用')

    indexed = {e['path']: e for e in index.get('entries', [])}
    if index.get('count') != len(index.get('entries', [])):
        issue('错误', '索引计数不一致', '_工具/索引.json', 'count 与记录数不同')
    if len(indexed) != len(index.get('entries', [])):
        issue('错误', '索引路径重复', '_工具/索引.json', '同一路径重复收录')
    for p in sorted(entries.keys() - indexed.keys()):
        issue('错误', '索引漏收', p, '实际知识条目未进入索引')
    for p in sorted(indexed.keys() - entries.keys()):
        issue('错误', '索引残留或范围异常', p, '索引中的路径未对应当前课程知识条目')
    for p in sorted(entries.keys() & indexed.keys()):
        if entries[p].get('yamlError'):
            continue  # Invalid source metadata cannot certify individual index fields.
        fm, old = entries[p]['fm'], indexed[p]
        diff = [k for k in FIELDS if normalized(fm.get(k), k) != normalized(old.get(k), k)]
        if old.get('file') != Path(p).stem:
            diff.append('file')
        if diff:
            detail = '; '.join(k + ': 索引=' + repr(old.get(k)) + '；源文件=' + repr(fm.get(k)) for k in diff)
            issue('错误', '索引属性不一致', p, detail)

    for label, keys in [('知识条目重名', lambda p, fm: [Path(p).stem]),
                        ('重复编号', lambda p, fm: [fm.get('id')]),
                        ('检索名称碰撞', lambda p, fm: [Path(p).stem, fm.get('name'), *(fm.get('aliases') if isinstance(fm.get('aliases'), list) else [])])]:
        lookup = defaultdict(set)
        for p, n in entries.items():
            for key in keys(p, n['fm']):
                if key:
                    lookup[str(key).casefold()].add(p)
        for key, paths in sorted(lookup.items()):
            if len(paths) > 1:
                issue('候选' if label == '检索名称碰撞' else '错误', label, sorted(paths)[0],
                      f'{key}；候选：' + '；'.join(sorted(paths)))

    incoming, outgoing = defaultdict(set), defaultdict(set)
    for a, b, _ in edges:
        if a != b:
            outgoing[a].add(b)
            incoming[b].add(a)
    isolated = []
    for p, n in entries.items():
        if n.get('yamlError'):
            continue  # Property link absence is a parser failure, not missing author intent.
        deps = {l['target'] for l in n['links'] if l['kind'] == 'dependency' and l.get('target') in entries}
        body = {l['target'] for l in n['links'] if l['kind'] == 'body' and l.get('target') in entries}
        core = {}
        for l in n['links']:
            if l['kind'] == 'body' and l.get('target') in entries and callout_at(texts.get(p, ''), l.get('line')) in CORE:
                core.setdefault(l['target'], l.get('line'))
        for target in sorted(core.keys() - deps - {p}):
            issue('候选', '核心引用未入依赖', p, '表述、证明或解答中的引用需判断是否直接依赖', target, core[target])
        for target in sorted(deps - body - {p}):
            issue('候选', '依赖缺正文引用', p, '已列入属性；正文未找到对应链接，需判断是否遗漏或仅属背景', target)
        if not incoming[p] and not outgoing[p] and not n.get('yamlError'):
            isolated.append(p)
            issue('提示', '知识关系孤立', p, '没有与其他知识条目的入链或出链；基础条目可以合理独立')

    cycles = strong_components(graph)
    for component in cycles:
        issue('候选', '依赖环', component[0], f'{len(component)} 个条目的强连通分量；需区分练习互引与证明循环：' + '；'.join(component))

    dv = live.get('dataview')
    if dv is None:
        issue('错误', 'Dataview不可用', '主页.md', '动态目录覆盖未验证')
    else:
        dv_entries = {p['path']: p for p in dv if course_of(p['path']) and p.get('type') in TYPES}
        for p in sorted(entries.keys() - dv_entries.keys()):
            issue('错误', '动态目录漏收', p, 'Dataview 未识别为知识条目')
        for p in sorted(dv_entries.keys() - entries.keys()):
            issue('错误', '动态目录残留', p, 'Dataview 结果未对应实际知识条目')
        for p in entries.keys() & dv_entries.keys():
            if entries[p]['fm']['type'] != dv_entries[p]['type']:
                issue('错误', '动态目录类型不一致', p, 'Dataview 与 Obsidian frontmatter 不同')

    stats, matrix = {}, defaultdict(lambda: defaultdict(lambda: Counter()))
    for a, b, k in sorted(edges):
        matrix[course_of(a)][course_of(b)][k] += 1
    for c in courses:
        ps = [p for p in entries if course_of(p) == c]
        stats[c] = dict(entries=len(ps), empty_dependencies=sum(not entries[p]['fm'].get('depends_on') and not entries[p].get('yamlError') for p in ps),
                        unknown_metadata=sum(bool(entries[p].get('yamlError')) for p in ps),
                        isolated=sum(p in isolated for p in ps), issues=sum(i['course'] == c for i in issues),
                        cross_dependencies=sum(counts['dependency'] for to, counts in matrix[c].items() if to != c),
                        semantic_reviewed=0)
    pairs = [dict(a=a, b=b, dep_ab=matrix[a][b]['dependency'], dep_ba=matrix[b][a]['dependency'],
                  body_ab=matrix[a][b]['body'], body_ba=matrix[b][a]['body'], status='已统计现有链接；语义待审')
             for a, b in itertools.combinations(courses, 2)]
    issues.sort(key=lambda i: (['错误', '待补', '候选', '提示'].index(i['level']), i['path'], i['kind'], str(i['target'])))
    for number, i in enumerate(issues, 1):
        i['id'] = f'I{number:05d}'
    return dict(schema=2, summary=dict(source_notes=len(texts), knowledge_entries=len(entries), courses=len(courses),
                app_recognized_entries=sum(n['appFm'].get('type') in TYPES for n in entries.values()),
                invalid_yaml_entries=sum(bool(n.get('yamlError')) for n in entries.values()),
                course_unresolved_occurrences=sum(i['kind']=='无法解析链接' and bool(i['course']) for i in issues),
                system_unresolved_occurrences=sum(i['kind']=='无法解析链接' and not i['course'] for i in issues),
                placeholder_unique_targets=len({i['detail'] for i in issues if i['kind']=='占位链接'}),
                placeholder_source_target_pairs=len({(i['path'], i['detail']) for i in issues if i['kind']=='占位链接'}),
                course_folders=len(directories), link_occurrences=sum(len(n['links']) for n in notes.values()),
                dependency_edges=sum(k == 'dependency' for _, _, k in edges),
                cross_dependency_edges=sum(k == 'dependency' and course_of(a) != course_of(b) for a,b,k in edges),
                isolated_entries=len(isolated), dependency_cycles=len(cycles),
                issues_by_kind=dict(Counter(i['kind'] for i in issues)), issues_by_level=dict(Counter(i['level'] for i in issues))),
                courses=stats, pairs=pairs, issues=issues, cycles=cycles,
                edges=[dict(source=a, target=b, kind=k) for a,b,k in sorted(edges)],
                coverage=[dict(path=p, structural='已检查', semantic='未审') for p in sorted(entries)])


def normalized(value, key):
    return (value or []) if key in {'aliases', 'depends_on'} else value


def write_text(path: Path, text: str):
    path.write_text(text, encoding='utf-8', newline='\n')


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')


def capture_code(script: Path) -> str:
    # Obsidian's Windows argument parser consumes nested double quotes. Encoding
    # the absolute module path also handles Chinese, spaces and quote characters.
    encoded = base64.b64encode(str(script).encode('utf-8')).decode('ascii')
    return ("JSON.stringify((()=>{const p=require('buffer').Buffer.from('" + encoded
            + "','base64').toString('utf8');delete require.cache[require.resolve(p)];return require(p)(app)})())")


def folder_home(folder: Path):
    home = folder / (folder.name + '.md')
    if not home.exists():
        write_text(home, '---\ntype: 目录\ncssclasses: [mk-dir-note]\n---\n\n```dataviewjs\nawait dv.view("_模板/脚本/目录")\n```\n')


def issue_table(items, existing):
    rows = ['| 编号 | 级别与问题 | 来源 | 目标／证据 |', '|---|---|---|---|']
    for i in items:
        source = wiki(i['path'], table=True) if i['path'] in existing else cell(i['path'])
        if i.get('line'):
            source += f"（第 {i['line']} 行）"
        target = wiki(i['target'], table=True) + '；' if i.get('target') in existing else ''
        rows.append(f"| {i['id']} | {i['level']}：{i['kind']} | {source} | {target}{cell(i['detail'])} |")
    return '\n'.join(rows)


def render_reports(root: Path, run: Path, result: dict, baseline: dict, live: dict):
    prefix = '---\ntype: 审查报告\nstatus: 待审\nsource: 自编；本地文件与 Obsidian 实时索引\n---\n\n'
    existing = {p.relative_to(root).as_posix() for p in source_paths(root)} | {'_工具/索引.json'}
    s = result['summary']
    intro = [prefix + '# 全库索引审查：第一阶段', '',
      f"采集时间：{live.get('started', '')} 至 {live.get('finished', '')}（UTC）。",
      f"基线提交：`{baseline['git_head']}`。本轮未修改课程笔记、用户属性或原索引。", '',
      '## 完成范围与边界', '',
      f"- 检查 {s['source_notes']} 篇范围内笔记，其中 {s['knowledge_entries']} 个课程知识条目、{s['courses']} 门课程。",
      f"- 磁盘条目中有 {s['app_recognized_entries']} 个被 Obsidian 正常识别，{s['invalid_yaml_entries']} 个 YAML 属性解析失败。无效属性条目保留在总数中，其依赖边可能未被应用收录。",
      f"- 检查 {s['course_folders']} 个课程体系文件夹首页，解析 {s['link_occurrences']} 处链接（含重复引用）。",
      '- 使用 Obsidian 实际目标解析、Dataview 条目清单及磁盘文件；代码块示例中的伪链接不计入正文链接。',
      '- 课程内容逐篇语义审查尚未完成；数学试审结论另见试审报告。结构检查通过不代表依赖语义完整。',
      '- 标题锚点按缓存标题精确匹配；未匹配项列为候选。附件只检查文件解析，PDF 页码有效性未核验。',
      '- 动态目录核对索引输入与首页脚本，尚未逐页进行界面点击验收。',
      '- 未打开原书逐页核对；没有把任何问题记为原书勘误。', '', '## 结果统计', '',
      '| 检查项 | 数量 |', '|---|---:|']
    intro += [f'| {cell(k)} | {v} |' for k,v in s['issues_by_kind'].items()]
    for k in ['缺文件夹首页', '首页类型异常', '首页目录脚本缺失', '知识条目重名', '重复编号', '索引漏收', '索引残留或范围异常']:
        if k not in s['issues_by_kind']:
            intro.append(f'| {k} | 0 |')
    intro += ['', f"课程笔记无法解析链接 {s['course_unresolved_occurrences']} 处；系统记录无法解析链接 {s['system_unresolved_occurrences']} 处。占位链接涉及 {s['placeholder_unique_targets']} 个不同目标、{s['placeholder_source_target_pairs']} 组来源与目标。",
              '同一问题可能触发多项检查：例如 YAML 解析失败与动态目录漏收可指向同一篇笔记，属性差异与解析器差异也可能重叠。表中为检查记录数，不能直接相加当作独立缺陷数。']
    intro += ['', f"直接依赖边 {s['dependency_edges']} 条，其中跨课程 {s['cross_dependency_edges']} 条。同一来源和目标的重复链接按一条边计。",
      f"知识关系孤立条目 {s['isolated_entries']} 个；依赖环候选 {s['dependency_cycles']} 组。二者均需结合内容判断。", '',
      '## 分课程结果', '', '| 课程 | 条目 | 空依赖 | 孤立 | 跨课依赖出边 | 问题与候选记录 |', '|---|---:|---:|---:|---:|---:|']
    for c, st in result['courses'].items():
        report = run.relative_to(root).as_posix() + '/课程-' + Path(c).name + '.md'
        intro.append(f"| {wiki(report, Path(c).name, table=True)} | {st['entries']} | {st['empty_dependencies']} | {st['isolated']} | {st['cross_dependencies']} | {st['issues']} |")
        body = prefix + '# ' + Path(c).name + '：索引审查\n\n机械检查已完成；逐篇数学语义仍待审。候选条目不会自动转成依赖。\n\n'
        body += issue_table([i for i in result['issues'] if i['course'] == c], existing) + '\n'
        write_text(run / ('课程-' + Path(c).name + '.md'), body)
    base = run.relative_to(root).as_posix()
    intro += ['', '## 详细结果', '', '- ' + wiki(base + '/跨课程关系.md'), '- ' + wiki(base + '/结构与系统问题.md'),
              '- 原始数据：`audit.json`、`live.json`、`baseline.json`、`integrity.json`。',
              '- 每条知识条目的机械／语义审查状态保存在 `audit.json` 的 `coverage` 中。', '',
              '## 下一阶段', '', '先处理已核实的索引和导航问题，再逐课程核对依赖候选；跨课程主题检查单独计进度。课程笔记修补需另行确认。']
    if result.get('pilot'):
        intro += ['', '## 定点数学试审', '',
                  f"主样本 {len(result['pilot']['primary'])} 篇，另核对 {len(result['pilot']['supporting'])} 篇引用目标。各项均未写回课程笔记。",
                  wiki(base + '/Weierstrass-Stone试审.md'), '',
                  '试审状态用于说明检查覆盖，不等同于全文数学正确性验收，也不表示整门课程已审完。']
    if (run / '执行摘要.md').exists():
        intro += ['', '## 建议先读', '', wiki(base + '/执行摘要.md'), wiki(base + '/验证说明.md')]
    write_text(run / '总报告.md', '\n'.join(intro) + '\n')
    pairlines = [prefix + '# 跨课程关系基线', '',
      '方向 A→B 表示 A 课程中的笔记引用 B 课程中的笔记。依赖列只统计 depends_on；正文列包含直接引用及一般参照，二者可能重叠。',
      '下面是全部课程配对的现有关系统计。零链接不能直接证明缺失联系；各配对的数学语义检查仍待开展。', '',
      '| 课程 A | 课程 B | 依赖 A→B | 依赖 B→A | 正文 A→B | 正文 B→A | 状态 |', '|---|---|---:|---:|---:|---:|---|']
    for p in result['pairs']:
        pairlines.append(f"| {Path(p['a']).name} | {Path(p['b']).name} | {p['dep_ab']} | {p['dep_ba']} | {p['body_ab']} | {p['body_ba']} | {p['status']} |")
    pairlines += ['', '## 可追溯的跨课程直接依赖', '', '| 来源 | 直接依赖目标 |', '|---|---|']
    for e in result['edges']:
        if e['kind'] == 'dependency' and course_of(e['source']) != course_of(e['target']):
            pairlines.append(f"| {wiki(e['source'], table=True)} | {wiki(e['target'], table=True)} |")
    write_text(run / '跨课程关系.md', '\n'.join(pairlines) + '\n')
    critical = [i for i in result['issues'] if i['level'] in {'错误', '待补'} or not i['course']]
    write_text(run / '结构与系统问题.md', prefix + '# 结构与系统问题\n\n' + issue_table(critical, existing) + '\n')
    folder_home(run)
    home = '---\ntype: 目录\ncssclasses: [mk-dir-note]\n---\n\n' + wiki(base + '/总报告.md', '打开本次审查总报告') + '\n\n```dataviewjs\nawait dv.view("_模板/脚本/目录")\n```\n'
    write_text(run / (run.name + '.md'), home)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run', 'analyze'])
    parser.add_argument('--run-dir', type=Path)
    parser.add_argument('--refresh-live', action='store_true', help='重新采集当前运行的应用索引；源文件仍须匹配原基线')
    args = parser.parse_args()
    outbase = ROOT / AUDIT_REL
    if args.action == 'run':
        run = outbase / datetime.now().astimezone().strftime('%Y-%m-%d-%H%M%S')
        baseline = dict(git_head=subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip(),
                        captured=datetime.now().astimezone().isoformat(), hashes=manifest(ROOT))
        run.mkdir(parents=True, exist_ok=False)
        folder_home(outbase)
        folder_home(run)
        write_json(run / 'baseline.json', baseline)
        live = capture_live(ROOT)
        write_json(run / 'live.json', live)
    else:
        if not args.run_dir or not args.run_dir.is_absolute():
            raise ValueError('--run-dir must be absolute')
        run = args.run_dir.resolve()
        if run.parent != outbase.resolve():
            raise ValueError('Run directory must be immediately inside audit report folder')
        baseline = json.loads((run / 'baseline.json').read_text(encoding='utf-8'))
        live = json.loads((run / 'live.json').read_text(encoding='utf-8'))
    now = manifest(ROOT)
    changes = sorted(p for p in baseline['hashes'].keys() | now.keys() if baseline['hashes'].get(p) != now.get(p))
    write_json(run / 'integrity.json', dict(checked=datetime.now().astimezone().isoformat(),
               protected_files=len(baseline['hashes']), changed=changes))
    if changes:
        raise RuntimeError('Source changes since baseline; recapture required: ' + repr(changes[:20]))
    if args.refresh_live and args.action == 'analyze':
        live = capture_live(ROOT)
        write_json(run / 'live.json', live)
    index = json.loads((ROOT / '_工具/索引.json').read_text(encoding='utf-8'))
    result = analyze(ROOT, live, index)
    pilot_file = run / 'semantic-pilot.json'
    if pilot_file.exists():
        pilot = json.loads(pilot_file.read_text(encoding='utf-8'))
        result['pilot'] = pilot
        for row in result['coverage']:
            if row['path'] in pilot['primary']:
                row['semantic'] = '定点试审；结论待确认，未作全文验收'
            elif row['path'] in pilot['supporting']:
                row['semantic'] = '作为引用目标核对；未作全文审查'
    write_json(run / 'audit.json', result)
    render_reports(ROOT, run, result, baseline, live)
    after = manifest(ROOT)
    changes = sorted(p for p in baseline['hashes'].keys() | after.keys() if baseline['hashes'].get(p) != after.get(p))
    write_json(run / 'integrity.json', dict(checked=datetime.now().astimezone().isoformat(), protected_files=len(after), changed=changes))
    if changes:
        raise RuntimeError('Source changes during analysis: ' + repr(changes[:20]))
    print(json.dumps(dict(run=str(run), summary=result['summary'], unchanged_files=len(after)), ensure_ascii=False, indent=2))


def capture_live(root: Path) -> dict:
    cli = shutil.which('obsidian')
    if not cli:
        raise RuntimeError('Obsidian CLI unavailable')
    completed = subprocess.run([cli, 'vault=MathDatabase', 'eval', 'code=' + capture_code(root / '_工具/audit_capture.js')],
                               capture_output=True, encoding='utf-8', errors='strict', timeout=180)
    lines = [line[3:] for line in completed.stdout.splitlines() if line.startswith('=> ')]
    if completed.returncode or len(lines) != 1:
        raise RuntimeError('Live capture failed: ' + completed.stdout[:2000] + completed.stderr[:1000])
    live = json.loads(lines[0])
    if Path(live['root']).resolve() != root.resolve() or live['vault'] != 'MathDatabase':
        raise RuntimeError('Wrong vault returned')
    return live


if __name__ == '__main__':
    main()
