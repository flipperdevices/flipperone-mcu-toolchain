"""Check that the smoke tests of all platforms agree on what must not depend on the host.

    python3 tests/smoke/compare.py <directory of run.py --digest-out files>

Every platform in the manifest needs a file, and all of them the same blink.uf2 and the
same shared directories (manifest `shared`; none at all is fine too).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from assembler import manifest  # noqa: E402

KEYS = ('blink_uf2', 'shared')
OPTIONAL = ('shared',)  # absent everywhere when no component shares directories


def problems(records: dict[str, dict], platforms: tuple[str, ...]) -> list[str]:
    """Every disagreement between the platforms' records, as readable lines."""
    found = [f'{name}: no record' for name in platforms if name not in records]
    for key in KEYS:
        values = {name: record.get(key) for name, record in records.items()}
        if key in OPTIONAL and not any(values.values()):
            continue
        found += [f'{name}: no {key}' for name, value in values.items() if not value]
        if len({value for value in values.values() if value}) > 1:
            pairs = sorted((name, value) for name, value in values.items() if value)
            found.append(f'{key} differs: ' + ', '.join(f'{name} {value[:12]}' for name, value in pairs))
    return found


def table(records: dict[str, dict]) -> str:
    rows = [f'| {name} | `{record.get("blink_uf2")}` | `{record.get("shared")}` |'
            for name, record in sorted(records.items())]
    return '\n'.join(['| Platform | blink.uf2 | shared directories |', '| --- | --- | --- |', *rows]) + '\n'


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    records = {}
    for path in sorted(Path(args[0]).glob('*.json')):
        record = json.loads(path.read_text())
        records[record['platform']] = record
    print(table(records))
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as out:
            out.write(table(records))
    found = problems(records, manifest.load().platforms)
    for line in found:
        print(f'[compare] {line}', file=sys.stderr)
    print('[compare] FAILED' if found else '[compare] every platform agrees')
    return 1 if found else 0


if __name__ == '__main__':
    raise SystemExit(main())
