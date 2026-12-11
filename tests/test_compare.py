import hashlib
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('compare', Path(__file__).parent / 'smoke' / 'compare.py')
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

PLATFORMS = ('linux-x86_64', 'darwin-arm64')


def record(name, blink='b' * 64, shared='s' * 64):
    return {'platform': name, 'blink_uf2': blink, 'shared': shared}


def test_agreeing_platforms_pass():
    assert compare.problems({p: record(p) for p in PLATFORMS}, PLATFORMS) == []


def test_a_different_blink_fails():
    records = {'linux-x86_64': record('linux-x86_64'), 'darwin-arm64': record('darwin-arm64', blink='c' * 64)}
    assert any('blink_uf2 differs' in line for line in compare.problems(records, PLATFORMS))


def test_a_missing_platform_or_value_fails():
    found = compare.problems({'linux-x86_64': record('linux-x86_64', shared=None),
                              'darwin-arm64': record('darwin-arm64')}, PLATFORMS)
    assert 'linux-x86_64: no shared' in found
    found = compare.problems({'linux-x86_64': record('linux-x86_64', shared=None)}, PLATFORMS)
    assert found == ['darwin-arm64: no record']  # no shared directories anywhere is fine


def test_main_reads_a_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(compare.manifest, 'load', lambda: type('M', (), {'platforms': PLATFORMS})())
    for p in PLATFORMS:
        (tmp_path / f'{p}.json').write_text(json.dumps(record(p)))
    assert compare.main([str(tmp_path)]) == 0
    (tmp_path / 'darwin-arm64.json').write_text(json.dumps(record('darwin-arm64', shared='t' * 64)))
    assert compare.main([str(tmp_path)]) == 1


def test_shared_digest_orders_names_case_sensitively(tmp_path):
    run_spec = importlib.util.spec_from_file_location('smoke_run', Path(__file__).parent / 'smoke' / 'run.py')
    run = importlib.util.module_from_spec(run_spec)
    run_spec.loader.exec_module(run)
    mf = run.manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    lib = tmp_path / c.dest / c.raw['shared']['paths'][0]
    lib.mkdir(parents=True)
    for name in ('b.a', 'C.a', 'a.a'):
        (lib / name).write_text(name)
    lines = '\n'.join(f'{c.dest}/{c.raw["shared"]["paths"][0]}/{name} {hashlib.sha256(name.encode()).hexdigest()}'
                      for name in ('C.a', 'a.a', 'b.a'))
    assert run.shared_digest(tmp_path, mf) == hashlib.sha256(lines.encode()).hexdigest()


def test_shared_digest_is_none_without_shared_directories(tmp_path, monkeypatch):
    run_spec = importlib.util.spec_from_file_location('smoke_run', Path(__file__).parent / 'smoke' / 'run.py')
    run = importlib.util.module_from_spec(run_spec)
    run_spec.loader.exec_module(run)
    mf = run.manifest.load()
    for c in mf.components:
        monkeypatch.setitem(c.raw, 'shared', None)
    assert run.shared_digest(tmp_path, mf) is None
