"""Conservative homework scaffolding guard (standard library, read-only CLI).

API: cleanup_body(body: str) -> tuple[str, list[dict]]; violations(body: str)
-> list[dict]. Full notes are accepted too; frontmatter is protected verbatim.
Actions use original-input character offsets [start, end), 1-based lines, an
exact original_text/removed_text, replacement, rule, action and reason. A
manual_review action has removed_text == '' and never changes its source.
Applying automatic actions in reverse offset order reconstructs the result.
Unknown provenance variants are review candidates, never broad text deletion.

CLI: python -B <absolute homework_style.py> [absolute files/directories ...]
     [--vault ABSOLUTE_VAULT] [--index ABSOLUTE_INDEX] [--json]
Without paths, the existing index supplies paths only. Current files are parsed
with index.parse_frontmatter (never index.main); stale type/body data is ignored.
Directories select current type: 作业; explicit files are always audited.
JSON is always written to stdout. Exit 0 = clean, 1 = findings (including manual
review), 2 = input/parse/read errors. No writes, subprocesses, or index rebuilds.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent.parent
GENERIC_LINES = frozenset({
    '以下照录原册的个人手写转录，保留原有错误、删改及旁注。',
    '以下照录整理册中的手写转录，保留原解中的错误、删改与识别疑点；批改见下方折叠栏。',
    '以下照录个人原稿，保留原解中的错误、删改和旁注。',
    '题目、我的原解、批改与参考解答均来自本次导入的整理册。保留原解中的错误和识别存疑；参考解答沿用整理册所标的补写、翻译或校订类别。',
    '原稿与参考解答分栏保留；“本次推导”“本次计算”等表述沿用原册，指原册整理过程。',
    '这些链接包含整题、小问或近似命题的关联；具体题设以本条题目为准，详细差异见[[数学分析1个人作业-来源对照与核验记录]]。',
})
GENERIC_STARTS = (
    '以下照录原册的个人手写转录', '以下照录整理册中的手写转录', '以下照录个人原稿',
    '题目、我的原解、批改与参考解答均来自本次导入', '原稿与参考解答分栏保留',
    '这些链接包含整题、小问或近似命题的关联',
)
NO_ANSWER = frozenset({
    '本份习题课未提供可对应的手写作业。', '未找到对应手写作答。',
    '未提供对应的个人手写解答。', '本批6页手稿未见本题作答。',
    '题单布置本题，5页手稿均未见对应作答。',
    '未找到对应手写作答。文件名为“第六周”的手写稿实际对应题单（五），本题不据该文件判定漏做。',
})
CALLOUT = re.compile(r'^\[!([\w-]+)\][+-]?[ \t]*(.*)$')
REFERENCE = re.compile(r'^(中文参考解答|参考解答|参考答案)(.*)$')
PROCESS = re.compile(r'^(?:原册|原答案|补写|个人原解|习题课|题单|AI|沿用|本次|中文|翻译|校订|整理|将所引)')
SECTION_SUFFIX = re.compile(r'[（(]§[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*(?:[、，,；;][ \t]*§?[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*)*[）)](?=[。.]?$)')
SOURCE_VALUE = re.compile(r'(?:(?:answers|tutorial)[\\_\w-]+[，,；; ]*)?(?:PDF)?第?[0-9,，、—–\- ]+页[。.]?', re.I)
PAGE_PREFIX = re.compile(r'^[（(]原答案(?:PDF)?第[0-9,，、—–\- ]+页[。.]?[）)]')


@dataclass(frozen=True)
class _Line:
    start: int
    end: int
    prefix: str
    content: str
    depth: int


def _lines(text):
    result, offset = [], 0
    for raw in text.splitlines(keepends=True):
        value = raw.rstrip('\r\n')
        match = re.match(r'^[ \t]{0,3}(?:>[ \t]?)*', value)
        prefix = match.group()
        result.append(_Line(offset, offset + len(raw), prefix, value[len(prefix):], prefix.count('>')))
        offset += len(raw)
    return result


def _action(text, start, end, replacement, rule, reason='', manual=False):
    original = text[start:end]
    return {'action': 'manual_review' if manual else ('remove' if not replacement else 'replace'),
            'rule': rule, 'start': start, 'end': end, 'line': text.count('\n', 0, start) + 1,
            'original_text': original, 'removed_text': '' if manual else original,
            'replacement': original if manual else replacement, 'reason': reason}


def _protected(text, lines):
    """Mask literal regions; incomplete delimiters protect the whole remaining tail."""
    mask, reports = bytearray(len(text)), []

    def protect(start, end, incomplete=''):
        mask[start:end] = b'\1' * (end - start)
        if incomplete:
            reports.append(_action(text, start, end, '', 'unsupported_block',
                                   'Unclosed ' + incomplete + '; retained verbatim.', True))

    first = lines[0].content.lstrip('\ufeff') if lines else ''
    if first == '---' and lines[0].depth == 0:
        end_line = next((line for line in lines[1:] if line.depth == 0 and line.content in ('---', '...')), None)
        protect(0, end_line.end if end_line else len(text), '' if end_line else 'frontmatter')
    i = 0
    while i < len(lines):
        line = lines[i]
        if mask[line.start:line.end].count(1):
            i += 1
            continue
        fence = re.fullmatch(r'(`{3,}|~{3,})([^\r\n]*)', line.content)
        if fence:
            marker = fence[1]
            closing = next((j for j in range(i + 1, len(lines))
                            if lines[j].depth == line.depth
                            and re.fullmatch(re.escape(marker[0]) + '{' + str(len(marker)) + ',}[ \t]*', lines[j].content)), None)
            protect(line.start, lines[closing].end if closing is not None else len(text),
                    '' if closing is not None else 'fence')
            i = closing + 1 if closing is not None else len(lines)
        else:
            if line.content.startswith(('    ', '\t')):
                protect(line.start, line.end)
            i += 1
    i = 0
    while i < len(text):
        if mask[i]:
            i += 1
            continue
        delimiter, close, kind = '', '', ''
        if text.startswith('<!--', i):
            delimiter, close, kind = '<!--', '-->', 'comment'
        elif text[i] == '`':
            delimiter = re.match(r'`+', text[i:])[0]
            close, kind = delimiter, 'inline code'
        elif text.startswith(('\\[', '\\('), i):
            delimiter = text[i:i + 2]
            close, kind = ('\\]' if delimiter == '\\[' else '\\)'), 'math'
        elif text[i] == '$' and not _escaped(text, i):
            delimiter = '$$' if text.startswith('$$', i) else '$'
            close, kind = delimiter, 'math'
        if not delimiter:
            i += 1
            continue
        j = i + len(delimiter)
        while True:
            j = text.find(close, j)
            if j < 0:
                break
            if (not mask[j] and not _escaped(text, j)
                    and (close[0] != '`' or (text[j - 1] != '`' and text[j + len(close):j + len(close) + 1] != '`'))
                    and (close != '$' or (text[j - 1] != '$' and text[j + 1:j + 2] != '$'))):
                break
            j += len(close)
        end = j + len(close) if j >= 0 else len(text)
        protect(i, end, '' if j >= 0 else kind)
        i = end
    return mask, reports


def _escaped(text, index):
    start = index
    while start > 0 and text[start - 1] == '\\':
        start -= 1
    return (index - start) % 2 == 1


def _callout_end(lines, index):
    """A same-depth adjacent callout starts a new block, even without a blank."""
    depth = lines[index].depth
    for j in range(index + 1, len(lines)):
        line = lines[j]
        if line.depth < depth or (line.depth == depth and CALLOUT.match(line.content)):
            lazy = (line.depth == 0 and bool(line.content.strip())
                    and not re.match(r'#{1,6}[ \t]|(?:[-*_][ \t]*){3,}$', line.content))
            return j, lazy
    return len(lines), False


def _sensitive(text):
    # Links in classification are explicitly removable; equations and original
    # hints/corrections there need a human to relocate them before removal.
    text = re.sub(r'!?\[\[.*?\]\]', '', text)
    return bool(re.search(r'[$`=<>≤≥≠∑∫]|\\[A-Za-z\[(]|识读|识别疑点|字迹|勘误|订正|提示[：:]|条件[：:]|原稿.*写|应为', text))


def _title(content):
    heading = re.match(r'^(#{1,6}[ \t]+)?(.*)$', content)
    lead, inner = heading[1] or '', heading[2]
    if inner.startswith(('**', '__')) and inner.endswith(inner[:2]) and len(inner) >= 4:
        return lead + inner[:2], inner[2:-2], inner[:2], True
    return lead, inner, '', bool(lead)


def _balanced(text):
    stack = []
    for char in text:
        if char in '（(':
            stack.append(char)
        elif char in '）)':
            if not stack or stack.pop() != ('（' if char == '）' else '('):
                return False
    return not stack


def _plan(body):
    lines = _lines(body)
    mask, actions = _protected(body, lines)
    covered = set()
    remarks = []
    for i, line in enumerate(lines):
        callout = CALLOUT.fullmatch(line.content)
        if not line.depth or not callout or mask[line.start:line.start + len(line.prefix) + 1].count(1):
            continue
        end_index, lazy = _callout_end(lines, i)
        end = lines[end_index - 1].end
        if callout[1] == 'remark' and callout[2] == '归类与关联':
            candidate = body[line.start:end]
            contents = '\n'.join(part.content for part in lines[i:end_index])
            manual = lazy or bool(mask[line.start:end].count(1)) or _sensitive(contents)
            actions.append(_action(body, line.start, end, '', 'classification_callout',
                                   'Protected content or ambiguous callout boundary.' if manual else '', manual))
            covered.update(range(i, end_index))
        elif callout[1] == 'remark' and callout[2] == '备注' and not lazy:
            remarks.append((i, end_index))

    section, subsection, ocr = '', '', False
    for i, line in enumerate(lines):
        content = line.content.rstrip(' \t')
        offset = line.start + len(line.prefix)
        if i in covered or (content and mask[offset]):
            continue
        callout = CALLOUT.fullmatch(content)
        if callout:
            section, subsection = callout[1], ''
            ocr = bool(re.search(r'识读|识别|核对记录', callout[2]))
            continue
        lead, title, trail, is_heading = _title(content)
        if is_heading:
            if title == '我的解答':
                section, subsection, ocr = 'my_answer', '', False
            elif re.match(r'^#{1,2}[ \t]', content) and line.depth == 0:
                section, subsection, ocr = '', '', False
            if re.search(r'识读|识别核对记录', title):
                ocr = True
            elif subsection or (is_heading and not re.search(r'识读|识别核对记录', title)):
                ocr = False
        if section == 'exercise' or ocr:
            continue

        def edit(start, end, replacement, rule, manual=False):
            if not mask[start:end].count(1) or manual:
                actions.append(_action(body, start, end, replacement, rule,
                                       'Unsupported or mixed provenance; retain for review.' if manual else '', manual))

        def whole(rule):
            edit(line.start, line.end, '', rule)

        if content in GENERIC_LINES:
            whole('generic_provenance')
            continue
        if content.startswith(GENERIC_STARTS):
            edit(offset, offset + len(content), '', 'generic_provenance', True)
            continue
        if section == 'my_answer':
            if content in NO_ANSWER:
                whole('no_handwritten_answer')
            continue
        if title.startswith(('**', '__')) and REFERENCE.match(title[2:]):
            edit(offset, offset + len(content), '', 'reference_heading', True)
            continue
        reference = REFERENCE.fullmatch(title) if is_heading else None
        if reference and reference[2].startswith(('与批改', '和批改')):
            reference = None
        if reference:
            subsection = 'reference'
            suffix = reference[2].strip()
            process = suffix.lstrip('（(:：').strip()
            supported = (not suffix or (suffix[0] in '（(:：' and PROCESS.match(process)
                                        and _balanced(suffix) and not _sensitive(suffix)))
            if supported:
                replacement = lead + '参考答案' + trail
                if content != replacement:
                    edit(offset, offset + len(content), replacement, 'reference_heading')
            else:
                edit(offset, offset + len(content), '', 'reference_heading', True)
            continue
        if is_heading and title.startswith('原册批改'):
            subsection = 'grading'
            start = offset + len(lead)
            edit(start, start + len('原册批改'), '批改', 'grading_heading')
        elif is_heading and title.startswith('逐小问记录'):
            subsection = 'items'
            for suffix in ('（原册）', '（原整理数据）'):
                if title == '逐小问记录' + suffix:
                    start = offset + len(lead) + len('逐小问记录')
                    edit(start, start + len(suffix), '', 'item_heading')
        elif is_heading and title not in ('补写解答。', '原答案中文翻译。'):
            subsection = ''
        if subsection == 'items' and re.match(r'[-*+][ \t]|\d+[.)][ \t]', content):
            suffix = SECTION_SUFFIX.search(content)
            if suffix:
                edit(offset + suffix.start(), offset + suffix.end(), '', 'taxonomy_suffix')

        # Source labels have explicit, narrow payload grammars. A correction
        # outside a bold source span survives; a correction inside is reviewed.
        source = re.match(r'^(\*\*|__)?(?:原答案来源|答案来源)[：:]', content)
        if source:
            marker = source[1]
            end = content.find(marker, source.end()) if marker else len(content)
            value = content[source.end():end] if end >= 0 else ''
            if end >= 0 and SOURCE_VALUE.fullmatch(value):
                stop = end + len(marker) if marker else end
                if not content[stop:].strip():
                    whole('source_metadata')
                else:
                    while stop < len(content) and content[stop] in ' \t':
                        stop += 1
                    edit(offset, offset + stop, '', 'source_metadata')
            else:
                edit(offset, offset + len(content), '', 'source_metadata', True)
            continue
        if content.startswith(('（原答案第', '(原答案第', '（原答案PDF', '(原答案PDF')):
            page = PAGE_PREFIX.match(content)
            if page:
                if content[page.end():].strip():
                    edit(offset, offset + page.end(), '', 'source_page_prefix')
                else:
                    whole('source_page_prefix')
            else:
                edit(offset, offset + len(content), '', 'source_page_prefix', True)
            continue
        if subsection == 'reference':
            prefix = re.match(r'^(?:(?:补写解答。|原答案中文翻译。)|(?:\*\*|__)(?:补写解答。|原答案中文翻译。)(?:\*\*|__))+[ \t]*', content)
            if prefix:
                if content[prefix.end():].strip():
                    edit(offset, offset + prefix.end(), '', 'process_prefix')
                else:
                    whole('process_prefix')

    # Only remarks emptied by approved generic removals are deleted. Unrelated
    # empty remarks and remaining mathematical links are left untouched.
    for start_index, end_index in remarks:
        start, end = lines[start_index].start, lines[end_index - 1].end
        contained = [a for a in actions if start <= a['start'] and a['end'] <= end]
        if not contained or any(a['action'] == 'manual_review' for a in contained):
            continue
        remaining = body[start:end]
        for action in sorted(contained, key=lambda a: a['start'], reverse=True):
            remaining = remaining[:action['start'] - start] + action['replacement'] + remaining[action['end'] - start:]
        rest = _lines(remaining)[1:]
        if all(not line.content.strip() for line in rest):
            actions = [a for a in actions if a not in contained]
            actions.append(_action(body, start, end, '', 'empty_remark'))
    return sorted(actions, key=lambda a: (a['start'], a['end'], a['rule']))


def violations(body: str) -> list[dict]:
    """Return exact automatic edits and retained manual-review candidates."""
    return _plan(body)


def cleanup_body(body: str) -> tuple[str, list[dict]]:
    """Pure, idempotent cleanup; never parse/rewrite frontmatter or write files."""
    actions = _plan(body)
    cleaned = body
    for action in reversed(actions):
        if action['action'] != 'manual_review':
            cleaned = cleaned[:action['start']] + action['replacement'] + cleaned[action['end']:]
    return cleaned, actions


def _absolute(value):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError('Expected absolute path: ' + value)
    return path.resolve()


def _read(path):
    with path.open(encoding='utf-8', newline='') as stream:
        return stream.read()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='*', help='Absolute Markdown files/directories (read-only)')
    parser.add_argument('--vault', default=str(ROOT))
    parser.add_argument('--index', help='Existing JSON index; never rebuilt')
    parser.add_argument('--json', action='store_true', help='JSON is the default output format')
    args = parser.parse_args(argv)
    errors, files, skipped = [], {}, 0
    try:
        vault = _absolute(args.vault)
        candidates = {}
        if args.paths:
            if args.index:
                raise ValueError('Use explicit paths or --index, not both.')
            for value in args.paths:
                path = _absolute(value)
                if path.is_dir():
                    for directory, dirs, names in os.walk(path, followlinks=False):
                        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and not (Path(directory) / d).is_symlink())
                        for name in sorted(names):
                            child = Path(directory) / name
                            if child.suffix.lower() == '.md' and not child.is_symlink():
                                candidates.setdefault(child.resolve(), False)
                else:
                    candidates[path] = True
        else:
            index_path = _absolute(args.index) if args.index else vault / '_工具' / '索引.json'
            inventory = json.loads(_read(index_path))
            entries = inventory.get('entries') if isinstance(inventory, dict) else inventory
            if not isinstance(entries, list):
                raise ValueError('Index must contain an entries list.')
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
                    raise ValueError('Index entry requires a string path.')
                relative = Path(entry['path'])
                target = (vault / relative).resolve()
                if relative.is_absolute() or not target.is_relative_to(vault):
                    raise ValueError('Index path escapes vault: ' + entry['path'])
                candidates[target] = False
        # Importing the existing pure parser does not invoke the index CLI.
        from index import parse_frontmatter
        for path, explicit in sorted(candidates.items(), key=lambda item: str(item[0])):
            try:
                if path.suffix.lower() != '.md':
                    raise ValueError('Expected a Markdown file.')
                text = _read(path)
                metadata, _ = parse_frontmatter(text.lstrip('\ufeff'))
                if not explicit and metadata.get('type') != '作业':
                    skipped += 1
                    continue
                findings = violations(text)
                files[str(path)] = findings
            except (OSError, ValueError) as exc:
                errors.append({'path': str(path), 'error': str(exc)})
    except (OSError, ValueError, TypeError) as exc:
        errors.append({'error': str(exc)})
    counts = Counter(a['rule'] for findings in files.values() for a in findings)
    residual = Counter(a['rule'] for findings in files.values() for a in findings if a['action'] == 'manual_review')
    report = {'summary': {'files_checked': len(files), 'files_skipped': skipped,
                          'files_with_violations': sum(bool(findings) for findings in files.values()),
                          'findings': sum(counts.values()), 'by_rule': dict(sorted(counts.items())),
                          'manual_review_by_rule': dict(sorted(residual.items()))},
              'files': [{'path': path, 'violations': findings} for path, findings in files.items() if findings],
              'errors': errors}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if errors else (1 if counts else 0)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
