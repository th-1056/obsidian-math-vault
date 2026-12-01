"""Read-only same-course homework duplicate checks and import preflight.

Exact statements are proof of duplicate content; textbook number matches alone
are candidates and never authorize a destructive merge.
"""
from __future__ import annotations

from collections import defaultdict
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def exercise_statement(body: str) -> str:
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines)
                  if re.match(r'^>\s*\[!exercise\]', line)), None)
    if start is None:
        return ''
    result = []
    for line in lines[start + 1:]:
        if not line.startswith('>') or re.match(r'^>\s*\[!\w+\]', line):
            break
        result.append(re.sub(r'^>[ \t]?', '', line))
    return '\n'.join(result)


def statement_key(body: str) -> str:
    text = exercise_statement(body)
    text = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'\2', text)
    text = re.sub(r'\\(?:left|right|displaystyle|quad|qquad)\b|\\[,;! ]', '', text)
    # Keep punctuation, exponents, subscripts, inequalities and all conditions.
    return re.sub(r'[\s$]', '', text)


def course(path: str) -> str:
    return '/'.join(path.replace('\\', '/').split('/')[:2])


def find_duplicates(entries: list[dict]) -> dict:
    exact, refs = defaultdict(list), defaultdict(list)
    for e in entries:
        key = statement_key(e['body'])
        if len(key) >= 24:
            exact[(course(e['path']), key)].append(e['path'])
        fm = e['fm']
        reference = fm.get('textbook_refs') or []
        if isinstance(reference, str):
            reference = [reference]
        for number in reference:
            refs[(course(e['path']), str(number))].append(e['path'])
    confirmed = [{'reason': 'same_course_exact_statement', 'paths': sorted(set(paths))}
                 for paths in exact.values() if len(set(paths)) > 1]
    candidates = [{'reason': 'textbook_reference_requires_statement_review',
                   'course': c, 'reference': n, 'paths': sorted(set(paths))}
                  for (c, n), paths in refs.items() if len(set(paths)) > 1]
    return {'confirmed': confirmed, 'candidates': candidates}


def assert_new_homework(candidate: dict, current: list[dict], target_path: str | None = None) -> None:
    """Refuse an identical exercise at a different path; allow updating itself."""
    key = statement_key(candidate['body'])
    if len(key) < 24:
        return
    for e in current:
        if e['path'] == (target_path or candidate['path']):
            continue
        if course(e['path']) == course(candidate['path']) and statement_key(e['body']) == key:
            raise ValueError('Duplicate homework; update existing note: ' + e['path'])


def load_entries(root: Path = ROOT) -> list[dict]:
    from index import parse_frontmatter
    entries = []
    for directory in root.iterdir():
        if not directory.is_dir() or not re.match(r'^\d{2} ', directory.name):
            continue
        for file in directory.rglob('*.md'):
            fm, body = parse_frontmatter(file.read_text(encoding='utf-8'))
            if fm.get('type') == '作业':
                entries.append({'path': file.relative_to(root).as_posix(), 'fm': fm, 'body': body})
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    result = find_duplicates(load_entries())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"同课程相同题面 {len(result['confirmed'])} 组；同题号待核对 {len(result['candidates'])} 组")
        for item in result['confirmed']:
            print('\n'.join(item['paths']) + '\n')
    return int(bool(result['confirmed']))


if __name__ == '__main__':
    raise SystemExit(main())
