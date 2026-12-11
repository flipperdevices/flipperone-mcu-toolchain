import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('compare', Path(__file__).parent / 'smoke' / 'compare.py')
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

PLATFORMS = ('linux-x86_64', 'darwin-arm64')


def record(name, blink='b' * 64, shared='s' * 64):
    return {'platform': name, 'blink_uf2': blink, 'gcc_shared': shared}


def test_agreeing_platforms_pass():
    assert compare.problems({p: record(p) for p in PLATFORMS}, PLATFORMS) == []


def test_a_different_blink_fails():
    records = {'linux-x86_64': record('linux-x86_64'), 'darwin-arm64': record('darwin-arm64', blink='c' * 64)}
    assert any('blink_uf2 differs' in line for line in compare.problems(records, PLATFORMS))


def test_a_missing_platform_or_value_fails():
    found = compare.problems({'linux-x86_64': record('linux-x86_64', shared=None)}, PLATFORMS)
    assert 'darwin-arm64: no record' in found and 'linux-x86_64: no gcc_shared' in found


def test_main_reads_a_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(compare.manifest, 'load', lambda: type('M', (), {'platforms': PLATFORMS})())
    for p in PLATFORMS:
        (tmp_path / f'{p}.json').write_text(json.dumps(record(p)))
    assert compare.main([str(tmp_path)]) == 0
    (tmp_path / 'darwin-arm64.json').write_text(json.dumps(record('darwin-arm64', shared='t' * 64)))
    assert compare.main([str(tmp_path)]) == 1
