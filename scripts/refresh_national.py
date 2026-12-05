#!/usr/bin/env python3
"""TEST-only changed-source refresh of the official CIS JŘ national feed.

The installed service runs this as root. Downloads and conversion happen in a
private stage; activation takes the official pipeline lock and compares the
current TEST release and data pointer before switching. Production is absent.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from convert_netex import convert
from official_sources import fetch
from verify_candidate import digest

ROOT = Path('/srv/eduvize-test-national-data')
GENS = ROOT / 'generations'
CURRENT = Path('/srv/eduvize-test/current')
LOCK = Path('/srv/eduvize-pipeline/worker.lock')
LEASE = Path('/srv/eduvize-pipeline/test-build-lease.json')
QUEUE = Path('/var/lib/eduvize-pipeline/queue')
GATE = 'eduvize-test-access-gateway.service'


def read(path):
    return json.loads(Path(path).read_text())


def atomic(path, value):
    path = Path(path)
    temp = path.with_name('.' + path.name + '.' + os.urandom(8).hex())
    with temp.open('xb') as stream:
        stream.write((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def fingerprint(code, baseline, names, cache):
    state = hashlib.sha256()
    for path in [code / 'convert_netex.py', code / 'stop_names.py', baseline]:
        state.update(hashlib.sha256(path.read_bytes()).digest())
    for name in names:
        digest = hashlib.sha256()
        with (cache / name).open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        state.update(digest.digest())
    return state.hexdigest()


def verify_basic(stage, expected):
    manifest = read(stage / 'manifest.json')
    if (manifest.get('source') != 'cisjr_netex'
            or manifest.get('source_sha256') != expected
            or manifest.get('generation_id') != expected
            or digest(stage) != manifest.get('payload_sha256')
            or len(list((stage / 'shards').glob('*.json.gz'))) != 256
            or manifest.get('stop_times', 0) < 10000000
            or manifest.get('stop_count', 0) < 30000
            or manifest.get('geocoded_stop_names', 0) < 25000):
        raise ValueError('Official national candidate failed structural checks')
    return manifest


def activate(stage, expected, before_release, before_generation, staged_manifest):
    with LOCK.open('r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (CURRENT.resolve() != before_release or (ROOT / 'national').resolve() != before_generation
                or LEASE.exists() or any(QUEUE.iterdir())):
            raise RuntimeError('TEST release or writer state changed during national refresh')
        if subprocess.run(['systemctl', 'is-active', '--quiet', GATE]).returncode:
            raise RuntimeError('TEST gateway is not active')
        if os.statvfs(ROOT).f_bavail * os.statvfs(ROOT).f_frsize < 32 * 1024**3:
            raise RuntimeError('Insufficient TEST space for rollback')
        target = GENS / expected
        if target.exists():
            old_manifest = verify_basic(target, expected)
            if old_manifest['payload_sha256'] != staged_manifest['payload_sha256']:
                raise RuntimeError('Same source fingerprint produced different payload')
            shutil.rmtree(stage)
        else:
            os.rename(stage, target)
            for path in target.rglob('*'):
                if path.is_symlink():
                    raise ValueError('Symlink in generated payload')
                path.chmod(0o555 if path.is_dir() else 0o444)
            target.chmod(0o555)
        link = ROOT / ('.national-' + os.urandom(8).hex())
        link.symlink_to(target.relative_to(ROOT))
        old_state = read(ROOT / 'STATUS.json')
        try:
            os.replace(link, ROOT / 'national')
            state = dict(old_state)
            state.update(status='OFFICIAL_CIS_NETEX_NATIONAL_ACTIVE',
                         active_generation=expected, previous_generation=before_generation.name,
                         source_sha256=expected, checked_at=datetime.now(timezone.utc).isoformat(),
                         last_activation=datetime.now(timezone.utc).isoformat(),
                         productionChanged=False)
            atomic(ROOT / 'STATUS.json', state)
        except BaseException:
            rollback = ROOT / ('.national-rollback-' + os.urandom(8).hex())
            rollback.symlink_to(before_generation.relative_to(ROOT))
            os.replace(rollback, ROOT / 'national')
            atomic(ROOT / 'STATUS.json', old_state)
            raise
        return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--deployment', choices=['test'], required=True)
    parser.add_argument('--code', type=Path, required=True)
    args = parser.parse_args()
    code = args.code.resolve()
    baseline = code / 'baseline-stops.json'
    if not baseline.is_file():
        raise RuntimeError('Frozen stop-name baseline missing')
    before_release = CURRENT.resolve()
    before_generation = (ROOT / 'national').resolve()
    cache = ROOT / 'cis-netex-source-cache'
    names, source_state = fetch(cache)
    expected = fingerprint(code, baseline, names, cache)
    active = read(before_generation / 'manifest.json')
    if active.get('source_sha256') == expected and digest(before_generation) == active.get('payload_sha256'):
        print(json.dumps({'status': 'UNCHANGED_VERIFIED', 'generation': expected}))
        return
    with tempfile.TemporaryDirectory(prefix='cis-netex-', dir=ROOT / 'work') as temp:
        stage = Path(temp) / 'national'
        convert(cache / names[0], cache / names[1], [cache / n for n in names[2:]],
                stage, baseline)
        manifest = verify_basic(stage, expected)
        subprocess.run([sys.executable, str(code / 'verify_candidate.py'), str(stage)],
                       check=True, timeout=600)
        manifest['source_archive_sha256'] = {n: source_state[n]['sha256'] for n in names}
        manifest['deployment_ready'] = True
        manifest['validation_blockers'] = []
        atomic(stage / 'manifest.json', manifest)
        target = activate(stage, expected, before_release, before_generation, manifest)
    print(json.dumps({'status': 'CHANGED_ATOMIC_ACTIVATION', 'generation': target.name,
                      'previous': before_generation.name, 'productionChanged': False}))


if __name__ == '__main__':
    main()
