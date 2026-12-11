import importlib.util
import os
import py_compile

import pytest

from assembler import components, manifest
from assembler.platforms import PLATFORMS
from tests.test_unpack import deb_with


def compiled(tmp_path, name, text):
    source = tmp_path / 'pkg' / f'{name}.py'
    source.parent.mkdir(exist_ok=True)
    source.write_text(text)
    os.utime(source, (1_790_000_000, 1_790_000_000))
    pyc = py_compile.compile(str(source), cfile=importlib.util.cache_from_source(str(source)),
                             invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    os.utime(source, (1_704_067_200, 1_704_067_200))  # what python-build-standalone ships
    return source, pyc


def test_restamp_makes_sources_match_their_bytecode(tmp_path):
    source, _ = compiled(tmp_path, 'mod', 'x = 1\n')
    assert components.restamp_pyc_sources(tmp_path) == 1
    assert int(source.stat().st_mtime) == 1_790_000_000


def test_restamp_skips_sources_whose_size_changed(tmp_path):
    source, _ = compiled(tmp_path, 'mod', 'x = 1\n')
    source.write_text('x = 12345\n')
    os.utime(source, (1_704_067_200, 1_704_067_200))
    assert components.restamp_pyc_sources(tmp_path) == 0
    assert int(source.stat().st_mtime) == 1_704_067_200


def test_restamp_ignores_hash_based_bytecode(tmp_path):
    source = tmp_path / 'mod.py'
    source.write_text('x = 1\n')
    py_compile.compile(str(source), invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    assert components.restamp_pyc_sources(tmp_path) == 0


def test_copy_licenses_requires_every_pattern_to_match(tmp_path):
    (tmp_path / 'tree' / 'top').mkdir(parents=True)
    (tmp_path / 'tree' / 'top' / 'LICENSE.md').write_text('l')
    components.copy_licenses(tmp_path / 'tree', ['*/LICENSE.md'], tmp_path / 'out')
    assert (tmp_path / 'out' / 'top' / 'LICENSE.md').read_text() == 'l'
    with pytest.raises(components.InstallError):
        components.copy_licenses(tmp_path / 'tree', ['*/COPYING'], tmp_path / 'out')


def test_drop_console_scripts_removes_files_and_record_lines(tmp_path):
    root = tmp_path / 'python'
    site = root / 'lib' / 'python3.12' / 'site-packages'
    info = site / 'tool-1.0.dist-info'
    info.mkdir(parents=True)
    (root / 'bin').mkdir()
    script = root / 'bin' / 'tool-cli'
    script.write_text('#!/abs/staging/python3\n')
    (site / 'tool.py').write_text('')
    (info / 'RECORD').write_text('../../../bin/tool-cli,sha256=x,22\ntool.py,sha256=y,0\n')
    components.drop_console_scripts(root, {script})
    assert not script.exists()
    assert (info / 'RECORD').read_text() == 'tool.py,sha256=y,0\n'


def test_keep_only_retains_listed_files(tmp_path):
    root = tmp_path / 'btstack'
    for rel in ('LICENSE', 'src/bluetooth.h', 'src/hci.c', 'port/big/blob', 'platform/embedded/hal_flash_bank.h'):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(rel)
    components.keep_only(root, ['LICENSE', 'src/bluetooth.h', 'platform/embedded/hal_flash_bank.h'])
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())
    assert files == ['LICENSE', 'platform/embedded/hal_flash_bank.h', 'src/bluetooth.h']
    with pytest.raises(components.InstallError):
        components.keep_only(root, ['src/hci.c'])


@pytest.fixture
def fake_tools(monkeypatch):
    """Package downloads served from local files; runpath changes recorded, not made."""
    served, runpaths = {}, []
    monkeypatch.setattr(components, 'fetch', lambda url, sha256, *_a, **_k: served[url])
    monkeypatch.setattr(components, 'patchelf', lambda *_a, **_k: 'patchelf')
    monkeypatch.setattr(components, 'set_runpath',
                        lambda _tool, binary, runpath: runpaths.append((binary.name, runpath)))
    return served, runpaths


def test_install_deb_copies_the_listed_libraries(tmp_path, fake_tools):
    served, runpaths = fake_tools
    mf = manifest.load()
    c = mf.component('libusb')
    platform = PLATFORMS['linux-x86_64']
    asset = c.asset(platform)
    (name, member), = asset.files
    served[asset.url] = deb_with(tmp_path / 'p.deb', [(member, b'elf'), (c.license_files[0], b'LGPL')])
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    components.install(c, mf, platform, bundle, tmp_path / 'cache', offline=True)
    assert (bundle / c.dest / name).read_bytes() == b'elf'
    assert (bundle / 'licenses' / 'libusb' / c.license_files[0]).read_text() == 'LGPL'
    assert runpaths == [(name, '$ORIGIN')]
    with pytest.raises(components.InstallError, match='already exists'):
        components.install(c, mf, platform, bundle, tmp_path / 'cache', offline=True)


def test_deb_components_are_skipped_off_linux(tmp_path, fake_tools):
    mf = manifest.load()
    components.install(mf.component('libusb'), mf, PLATFORMS['darwin-arm64'], tmp_path, tmp_path, offline=True)
    assert list(tmp_path.iterdir()) == []


def test_install_files_puts_the_runtime_next_to_each_tool(tmp_path, fake_tools):
    import zipfile
    served, _ = fake_tools
    mf = manifest.load()
    c = mf.component('msvc-runtime-arm64')
    platform = PLATFORMS['windows-arm64']
    asset = c.asset(platform)
    wheel = tmp_path / 'rt.whl'
    with zipfile.ZipFile(wheel, 'w') as zf:
        for member in sorted({member for _, member in asset.files}):
            zf.writestr(member, member.rsplit('/', 1)[-1])
        zf.writestr(c.license_files[0], 'license')
    served[asset.url] = wheel
    bundle = tmp_path / 'bundle'
    for target, _ in asset.files:
        (bundle / target).parent.mkdir(parents=True, exist_ok=True)
    components.install(c, mf, platform, bundle, tmp_path / 'cache', offline=True)
    for target, member in asset.files:
        assert (bundle / target).read_text() == member.rsplit('/', 1)[-1]
    assert (bundle / 'licenses' / c.name / c.license_files[0]).read_text() == 'license'
    with pytest.raises(components.InstallError, match='already exists'):
        components.install(c, mf, platform, bundle, tmp_path / 'cache', offline=True)


def test_files_components_are_skipped_where_not_listed(tmp_path, fake_tools):
    mf = manifest.load()
    components.install(mf.component('msvc-runtime-arm64'), mf, PLATFORMS['windows-x64'], tmp_path, tmp_path,
                       offline=True)
    assert list(tmp_path.iterdir()) == []


def gcc_archive(path, host):
    """An xPack-like GCC archive: host programs, target libraries, and host dirs inside them."""
    from tests.test_unpack import tar_with
    gcc = 'xpack/lib/gcc/arm-none-eabi/14.2.1'
    return tar_with(path, [
        ('xpack/bin/arm-none-eabi-gcc', 'file', f'{host} gcc'.encode()),
        ('xpack/arm-none-eabi/lib/libc.a', 'file', f'{host} libc'.encode()),
        (f'{gcc}/libgcc.a', 'file', f'{host} libgcc'.encode()),
        (f'{gcc}/plugin/{host}.so', 'file', b'host plugin'),
        (f'{gcc}/install-tools/fixincl', 'file', f'{host} fixincl'.encode()),
    ])


def test_shared_directories_come_from_one_platform(tmp_path, fake_tools):
    served, _ = fake_tools
    mf = manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    for name, host in (('linux-x86_64', 'linux'), ('darwin-arm64', 'darwin')):
        served[c.asset(PLATFORMS[name]).url] = gcc_archive(tmp_path / f'{host}.tar.gz', host)
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    components.install(c, mf, PLATFORMS['darwin-arm64'], bundle, tmp_path / 'cache', offline=True)
    gcc = bundle / c.dest
    target = gcc / 'lib/gcc/arm-none-eabi/14.2.1'
    assert (gcc / 'bin/arm-none-eabi-gcc').read_text() == 'darwin gcc'
    assert (gcc / 'arm-none-eabi/lib/libc.a').read_text() == 'linux libc'
    assert (target / 'libgcc.a').read_text() == 'linux libgcc'
    assert sorted(p.name for p in (target / 'plugin').iterdir()) == ['darwin.so']
    assert (target / 'install-tools/fixincl').read_text() == 'darwin fixincl'


def test_the_source_platform_installs_its_own_archive(tmp_path, fake_tools):
    served, _ = fake_tools
    mf = manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    platform = PLATFORMS['linux-x86_64']
    served[c.asset(platform).url] = gcc_archive(tmp_path / 'linux.tar.gz', 'linux')
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    components.install(c, mf, platform, bundle, tmp_path / 'cache', offline=True)
    assert c.shared(platform) is None
    assert (bundle / c.dest / 'arm-none-eabi/lib/libc.a').read_text() == 'linux libc'


def test_a_missing_shared_directory_fails(tmp_path, fake_tools):
    from tests.test_unpack import tar_with
    served, _ = fake_tools
    mf = manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    served[c.asset(PLATFORMS['linux-x86_64']).url] = tar_with(
        tmp_path / 'linux.tar.gz', [('xpack/bin/arm-none-eabi-gcc', 'file', b'gcc')])
    served[c.asset(PLATFORMS['darwin-arm64']).url] = gcc_archive(tmp_path / 'darwin.tar.gz', 'darwin')
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    with pytest.raises(components.InstallError, match='not a directory in both archives'):
        components.install(c, mf, PLATFORMS['darwin-arm64'], bundle, tmp_path / 'cache', offline=True)
    assert not (bundle / c.dest).exists()


def test_toolchain_json_records_the_shared_archive():
    import json

    from assembler import provenance
    mf = manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    source = c.asset(PLATFORMS['linux-x86_64'])
    darwin = json.loads(provenance.toolchain_json(mf, PLATFORMS['darwin-arm64'], 'v0', 'c' * 40, 0))
    assert darwin['components'][c.name]['shared'] == {
        'from': 'linux-x86_64', 'url': source.url, 'sha256': source.sha256, 'paths': list(c.raw['shared']['paths']),
        'keep': list(c.raw['shared']['keep'])}
    linux = json.loads(provenance.toolchain_json(mf, PLATFORMS['linux-x86_64'], 'v0', 'c' * 40, 0))
    assert 'shared' not in linux['components'][c.name]


def install_gcc(tmp_path, fake_tools, own_entries, source_entries=None):
    from tests.test_unpack import tar_with
    served, _ = fake_tools
    mf = manifest.load()
    c = mf.component('arm-none-eabi-gcc')
    served[c.asset(PLATFORMS['linux-x86_64']).url] = (
        gcc_archive(tmp_path / 'linux.tar.gz', 'linux') if source_entries is None
        else tar_with(tmp_path / 'linux.tar.gz', source_entries))
    served[c.asset(PLATFORMS['darwin-arm64']).url] = tar_with(tmp_path / 'darwin.tar.gz', own_entries)
    bundle = tmp_path / 'bundle'
    bundle.mkdir()
    components.install(c, mf, PLATFORMS['darwin-arm64'], bundle, tmp_path / 'cache', offline=True)
    return bundle / c.dest / 'lib/gcc/arm-none-eabi/14.2.1'


DARWIN_BASE = [
    ('xpack/bin/arm-none-eabi-gcc', 'file', b'darwin gcc'),
    ('xpack/arm-none-eabi/lib/libc.a', 'file', b'darwin libc'),
    ('xpack/lib/gcc/arm-none-eabi/14.2.1/libgcc.a', 'file', b'darwin libgcc'),
]


def test_a_kept_directory_the_bundle_lacks_is_not_taken_from_the_source(tmp_path, fake_tools):
    target = install_gcc(tmp_path, fake_tools, DARWIN_BASE + [
        ('xpack/lib/gcc/arm-none-eabi/14.2.1/plugin/darwin.so', 'file', b'host plugin')])
    assert not (target / 'install-tools').exists()
    assert (target / 'libgcc.a').read_text() == 'linux libgcc'


def test_a_kept_symlink_stays_a_symlink(tmp_path, fake_tools):
    target = install_gcc(tmp_path, fake_tools, DARWIN_BASE + [
        ('xpack/lib/gcc/arm-none-eabi/14.2.1/plugin/darwin.so', 'file', b'host plugin'),
        ('xpack/lib/gcc/arm-none-eabi/14.2.1/install-tools', 'symlink', 'plugin')])
    assert (target / 'install-tools').is_symlink() and os.readlink(target / 'install-tools') == 'plugin'


def test_a_keep_path_in_neither_archive_fails(tmp_path, fake_tools):
    linux = [(name.replace('darwin', 'linux'), kind, payload) for name, kind, payload in DARWIN_BASE]
    with pytest.raises(components.InstallError, match='is in neither archive'):
        install_gcc(tmp_path, fake_tools, DARWIN_BASE, linux)
