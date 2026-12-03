#!/usr/bin/env python3
"""Offline integrity and known-stop checks for a staged CIS JŘ generation."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path


def digest(root):
    state = hashlib.sha256()
    for name in ['stops.json'] + [f'shards/{n:02x}.json.gz' for n in range(256)]:
        path = root / name
        if not path.is_file() or path.is_symlink():
            raise ValueError('Missing or indirect payload: ' + name)
        state.update(name.encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    return state.hexdigest()


def active(service, day):
    key = day.strftime('%Y%m%d')
    exception = service['exceptions'].get(key)
    if exception is not None:
        return exception == 1
    return service['start'] <= key <= service['end'] and bool(service['days'][day.weekday()])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--supplement', type=Path)
    args = parser.parse_args()
    root = args.candidate
    manifest = json.loads((root / 'manifest.json').read_text())
    assert digest(root) == manifest['payload_sha256']
    catalog = json.loads((root / 'stops.json').read_text())
    names = set(catalog['stops'])
    assert len(names) == manifest['stop_count']
    seen = set()
    departures = 0
    for number in range(256):
        key = f'{number:02x}'
        with gzip.open(root / 'shards' / (key + '.json.gz'), 'rt') as stream:
            feed = json.load(stream)
        assert feed['feed_version'] == manifest['feed_version']
        assert feed['generated_at'] == manifest['generated_at']
        for name, rows in feed['stops'].items():
            assert hashlib.sha256(name.encode()).hexdigest()[:2] == key
            assert name in names
            seen.add(name)
            for clock, index, _ in rows:
                # Cross-border rail services can carry a -1 service-day offset.
                assert -86400 <= clock <= 172800 and 0 <= index < len(feed['trips'])
                assert feed['trips'][index][1] in feed['services']
            departures += len(rows)
    assert names == seen
    assert departures == manifest['stop_times']
    school_rows = []
    if args.supplement:
        school = 'Trutnov, ZŠ Komenského'
        assert school in names
        key = hashlib.sha256(school.encode()).hexdigest()[:2]
        with gzip.open(root / 'shards' / (key + '.json.gz'), 'rt') as stream:
            feed = json.load(stream)
        school_rows = [(clock, feed['trips'][index], feed['services'][feed['trips'][index][1]])
                       for clock, index, _ in feed['stops'][school]
                       if feed['trips'][index][2] in ('2', '4', '7')]
        supplement = json.loads(args.supplement.read_text())
        assert len(school_rows) == len(supplement['rows']) == 121
        start = dt.date.fromisoformat(supplement['valid_from'])
        end = dt.date.fromisoformat(supplement['valid_to'])
        expected = []
        actual = []
        day = start
        while day <= end:
            for clock, trip_index, _ in supplement['rows']:
                trip = supplement['trips'][trip_index]
                if active(supplement['services'][trip[1]], day):
                    expected.append((day.isoformat(), clock, trip[2]))
            for clock, trip, service in school_rows:
                if active(service, day):
                    actual.append((day.isoformat(), clock, trip[2]))
            day += dt.timedelta(days=1)
        assert sorted(expected) == sorted(actual), (len(expected), len(actual))
    print(json.dumps({'stops': len(names), 'departures': departures,
                      'geocoded': len(catalog.get('coordinates', {})),
                      'school_rows': len(school_rows),
                      'name_resolution': manifest.get('stop_name_resolution')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
