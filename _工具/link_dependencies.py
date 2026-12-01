"""Materialize recorded dependencies as safe body links; source mathematics stays intact.

All filesystem arguments are absolute. build_plan is read-only; apply_plan verifies
the entire batch before writing and rechecks each source hash immediately before it.
This tool does not infer new mathematics or change frontmatter.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
from pathlib import Path
import re

from audit_links import course_of, TYPES
from index import parse_frontmatter

# Read compatibility for old plans only; newly generated notes use no markers.
START = '<!-- dependency-navigation:start -->'
END = '<!-- dependency-navigation:end -->'
NAV = re.compile(re.escape(START) + r'.*?' + re.escape(END), re.S)
FM = re.compile(r'\A(?:\ufeff)?---\r?\n.*?\r?\n---(?:\r?\n)?', re.S)
WIKI = re.compile(r'(!?)\[\[([^\]\n]+)\]\]')


def safe_path(root: Path, relative: str) -> Path:
    root = root.resolve()
    p = (root / relative).resolve()
    if not p.is_relative_to(root) or p == root or not relative.endswith('.md'):
        raise ValueError('Expected Markdown note strictly inside vault: ' + relative)
    return p


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def strip_navigation(text: str) -> str:
    if text.count(START) != text.count(END) or text.count(START) > 1:
        raise ValueError('Unbalanced or duplicate dependency-navigation markers')
    if START in text and text.index(END) < text.index(START):
        raise ValueError('Reversed dependency-navigation markers')
    return NAV.sub('', text)


def visible_text(text: str) -> str:
    """Equivalence oracle for source content, with legacy marker compatibility."""
    text = strip_navigation(text).replace('\r\n', '\n')
    def unwrap(m):
        if m[1]:
            return m[0]  # Embeds are not text; preserve them exactly.
        inner = m[2].replace('\\|', '|')
        return inner.split('|', 1)[1] if '|' in inner else inner
    return WIKI.sub(unwrap, text).rstrip()


def math_tokens(text: str) -> list[str]:
    text = strip_navigation(text).replace('\r\n', '\n')
    return [text[a:b] for a,b in math_spans(text)]


def nonmath_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    fm = FM.match(text)
    if fm:
        spans.append(fm.span())
    patterns = [r'<!--.*?-->', r'!?\[\[[^\]]*\]\]',
                r'!?\[[^\]\n]*\]\([^\n]*?\)', r'!?\[[^\]\n]*\](?:\[[^\]\n]*\])?']
    for pattern in patterns:
        spans.extend(m.span() for m in re.finditer(pattern, text, re.S))
    offset, fence_start, fence = 0, None, None
    for line in text.splitlines(keepends=True):
        match = re.match(r'^\s*(?:>\s*)?(`{3,}|~{3,})', line)
        if match:
            if fence_start is None:
                fence_start, fence = offset, match[1]
            elif match[1][0] == fence[0] and len(match[1]) >= len(fence) and not line[match.end():].strip():
                spans.append((fence_start, offset + len(line)))
                fence_start, fence = None, None
        if re.match(r'^\s*(?:>\s*)?(?:#{1,6}\s|\[!\w+\])', line):
            spans.append((offset, offset + len(line)))
        offset += len(line)
    if fence_start is not None:
        raise ValueError('Unclosed code fence; do not append navigation')
    masked = mask_spans(text, spans)
    for m in re.finditer(r'(?<!`)(`+)(?!`)([\s\S]*?)(?<!`)\1(?!`)', masked):
        spans.append(m.span())
    return spans


def mask_spans(text: str, spans: list[tuple[int,int]]) -> str:
    chars = list(text)
    for a,b in spans:
        chars[a:b] = ['\n' if ch == '\n' else ' ' for ch in text[a:b]]
    return ''.join(chars)


def math_spans(text: str) -> list[tuple[int,int]]:
    masked = mask_spans(text, nonmath_spans(text))
    return [m.span() for m in re.finditer(r'(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<!\\)\$[^\n$]*?(?<!\\)\$', masked)]


def protected_spans(text: str) -> list[tuple[int,int]]:
    return nonmath_spans(text) + math_spans(text)


def table_position(text: str, position: int) -> bool:
    rows = text.splitlines(keepends=True)
    offset, current = 0, 0
    for i,row in enumerate(rows):
        if offset + len(row) > position:
            current = i; break
        offset += len(row)
    clean = lambda s: re.sub(r'^\s*(?:>\s*)*', '', s).strip()
    if clean(rows[current]).startswith('|'):
        return True
    # A table separator activates all contiguous pipe-containing rows below it.
    for i in range(current, -1, -1):
        row = clean(rows[i])
        if not row or '|' not in row:
            break
        cells = row.strip('|').split('|')
        if len(cells) >= 2 and all(re.fullmatch(r'\s*:?-{3,}:?\s*', c) for c in cells):
            return True
    if current+1 < len(rows):
        cells = clean(rows[current+1]).strip('|').split('|')
        return len(cells) >= 2 and all(re.fullmatch(r'\s*:?-{3,}:?\s*', c) for c in cells)
    return False


def is_safe_span(text: str, start: int, end: int, homework: bool = False) -> bool:
    if any(start < b and end > a for a, b in protected_spans(text)):
        return False
    # Never expose an added solving hint in homework statements or student answers.
    if homework:
        kind = ''
        for line in text[:start].splitlines():
            m = re.match(r'^>\s*\[!(\w+)\]', line)
            if m:
                kind = m[1]
            elif not line.startswith('>'):
                kind = ''
        if kind != 'solution':
            return False
    return True


def insert_mention(text: str, labels: list[str], target: str, homework: bool = False,
                   blocked_terms: list[str] | None = None) -> tuple[str, bool]:
    options = []
    blocked = [m.span() for word in (blocked_terms or []) for m in re.finditer(re.escape(word), text)]
    for label in sorted(set(labels), key=lambda s: (-len(s), s)):
        pattern = re.escape(label)
        if label and label[0].isascii() and label[0].isalnum():
            pattern = r'(?<![A-Za-z0-9_])' + pattern
        if label and label[-1].isascii() and label[-1].isalnum():
            pattern += r'(?![A-Za-z0-9_])'
        for m in re.finditer(pattern, text):
            if not is_safe_span(text, m.start(), m.end(), homework):
                continue
            if any(a <= m.start() and b >= m.end() and b-a > len(label) for a,b in blocked):
                continue
            options.append((m.start(), -len(label), m.end(), label))
    if options:
        start, _, end, label = min(options)
        table = table_position(text, start)
        sep = '\\|' if table else '|'
        linked = '[[' + target + sep + label + ']]'
        return text[:start] + linked + text[end:], True
    return text, False


def unique_labels(entries: list[dict]) -> dict[str, list[str]]:
    owners = defaultdict(set)
    for e in entries:
        fm = e['fm']
        for name in [fm.get('name'), *(fm.get('aliases') or [])]:
            if isinstance(name, str) and len(name) >= 4 and not re.search(r'[$\\\[\]\n|=:]', name):
                owners[name].add(e['path'])
    labels = {e['path']: [] for e in entries}
    for name, paths in owners.items():
        if len(paths) == 1:
            labels[next(iter(paths))].append(name)
    return labels


def navigation_block(source: str, dependencies: list[dict]) -> str:
    groups = defaultdict(list)
    for d in dependencies:
        c = course_of(d['path'])
        group = '本课程' if c == course_of(source) else ('跨课程·' + re.sub(r'^\d+\s+', '', Path(c).name) if c else '其他条目')
        # Bare mathematical labels are unnecessary in navigation; filenames are stable.
        label = d.get('label') or re.sub(r'^\S+\s+', '', d['file'])
        label = re.sub(r'[$|\[\]\r\n]', '', label)
        groups[group].append('[[' + d['file'] + '|' + label + ']]')
    lines = ['> [!note]- 前置条目']
    for group in sorted(groups, key=lambda k: (k != '本课程', k)):
        lines.append('> - ' + group + '：' + '、'.join(groups[group]))
    return '\n'.join(lines) + '\n'


def build_plan(root: Path, live: dict) -> dict:
    entries = [dict(n, file=Path(n['path']).stem) for n in live['notes'] if course_of(n['path']) and n['fm'].get('type') in TYPES]
    by_path = {e['path']: e for e in entries}
    labels = unique_labels(entries)
    concepts = defaultdict(set)
    for d in entries:
        for label in [d['fm'].get('name'), *(d['fm'].get('aliases') or [])]:
            if isinstance(label, str) and len(label) >= 2:
                concepts[label].add(d['path'])
    changes, skipped = [], []
    for e in entries:
        source = e['path']
        raw = safe_path(root, source).read_bytes()
        if e.get('sha256') != digest(raw):
            raise ValueError('Stale or absent snapshot hash: ' + source)
        old = raw.decode('utf-8')
        # Preserve the previously generated block and recognize its links via live cache.
        strip_navigation(old)  # reject malformed markers before proposing anything
        body_targets = {l['target'] for l in e['links'] if l['kind'] == 'body' and l.get('target')}
        missing = []
        seen = set()
        for link in e['links']:
            if link['kind'] != 'dependency':
                continue
            target = link.get('target')
            if not target or target not in by_path or target == source:
                skipped.append({'source': source, 'link': link['link'], 'reason':'unresolved, non-entry or self'})
            elif target not in body_targets and target not in seen:
                seen.add(target)
                missing.append(target)
        if not missing:
            continue
        protected_spans(old)  # reject unterminated code blocks even for fallback-only notes
        if e['fm'].get('status') != '待审':
            raise ValueError('Need app property update to mark edited note 待审: ' + source)
        text, fallback, actions = old, [], []
        for target in missing:
            d = by_path[target]
            blockers = [word for word, owners in concepts.items() if target not in owners
                        and any(label in word and label != word for label in labels[target])]
            text, hit = insert_mention(text, labels[target], d['file'], e['fm']['type'] == '作业', blockers)
            actions.append({'target':target, 'kind':'inline' if hit else 'navigation', 'cross_course':course_of(target)!=course_of(source)})
            if not hit:
                fallback.append({'path':target, 'file':d['file'], 'label':d['file'].split(' ',1)[-1]})
        # Validate the original content before appending the separately generated
        # callout. Markerless navigation already in the source stays protected.
        text = text.replace('\r\n', '\n')
        if visible_text(text) != visible_text(old) or math_tokens(text) != math_tokens(old):
            raise ValueError('Unexpected content change: ' + source)
        if fallback:
            if START in text or re.search(r'^>\s*\[!note\]-\s+前置条目(?:\s|（|$)', text, re.M):
                raise ValueError('New missing links beside old generated block; refresh block explicitly: ' + source)
            text = text.rstrip() + '\n\n' + navigation_block(source, fallback)
        fm_before, _ = parse_frontmatter(old)
        fm_after, _ = parse_frontmatter(text)
        if fm_before != fm_after:
            raise ValueError('Frontmatter changed: ' + source)
        changes.append({'path':source,'before_sha256':digest(raw),'after_sha256':digest(text.encode('utf-8')),
                        'after':text,'actions':actions})
    return {'changes':changes,'skipped':skipped}


def apply_plan(root: Path, plan: dict) -> list[dict]:
    """Offline fixture helper. Live-vault writes must use apply_link_plan.cjs."""
    if root.resolve() == Path(__file__).resolve().parent.parent:
        raise RuntimeError('Use Obsidian vault.process for live-vault writes')
    for row in plan['changes']:
        p = safe_path(root, row['path'])
        if digest(p.read_bytes()) != row['before_sha256']:
            raise RuntimeError('Source changed since plan: ' + row['path'])
    applied = []
    for row in plan['changes']:
        p = safe_path(root, row['path'])
        if digest(p.read_bytes()) != row['before_sha256']:
            raise RuntimeError('Concurrent edit: ' + row['path'])
        # Write the validated UTF-8/LF plan in an isolated fixture only.
        p.write_bytes(row['after'].encode('utf-8'))
        if digest(p.read_bytes()) != row['after_sha256']:
            raise RuntimeError('Post-write hash mismatch: ' + row['path'])
        applied.append({k:v for k,v in row.items() if k != 'after'})
    return applied
