#!/usr/bin/env python3
"""Extract verified Trutnov MHD from the official CIS JŘ JDF archive.

This importer deliberately fails closed on unknown JDF versions/codes. It is a
scoped bridge until a nationwide CIS JŘ converter replaces the older GTFS feed.
"""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

URL = 'https://portal.cisjr.cz/pub/JDF/JDF.zip'
LINES = {'695212': '2', '695214': '4', '695217': '7'}
STOP = 'Trutnov, ZŠ Komenského'


def records(archive, name):
    text = archive.read(name + '.txt').decode('cp1250')
    return [next(csv.reader([line.removesuffix(';')])) for line in text.splitlines() if line]


def date(value):
    return dt.datetime.strptime(value, '%d%m%Y').date()


def active_on(day, codes, exceptions):
    # The scoped lines use X (working days) and 6/+ (weekends/holidays).
    # November 21–December 12, 2026 contains no Czech statutory holiday.
    if codes == ('X',):
        active = day.weekday() < 5
    elif codes == ('6', '+'):
        active = day.weekday() >= 5
    else:
        raise ValueError(f'Unsupported service code combination: {codes}')
    permitted_ranges = [(start, end) for kind, start, end in exceptions if kind == '1']
    if permitted_ranges and not any(start <= day <= end for start, end in permitted_ranges):
        active = False
    for kind, start, end in exceptions:
        if start <= day <= end:
            if kind == '4':
                active = False
            elif kind == '1':
                pass
            else:
                raise ValueError(f'Unsupported JDF time code: {kind}')
    return active


def extract(path, start, end):
    if start < dt.date(2026, 11, 21) or end > dt.date(2026, 12, 12):
        raise ValueError('Scoped calendar is verified only for 2026-11-21 through 2026-12-12')
    archive_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    found = {}
    with zipfile.ZipFile(path) as root:
        for filename in root.namelist():
            with zipfile.ZipFile(io.BytesIO(root.read(filename))) as batch:
                line = records(batch, 'Linky')[0]
                if line[0] not in LINES:
                    continue
                if line[0] in found:
                    raise ValueError(f'Duplicate line {line[0]}')
                if records(batch, 'VerzeJDF')[0][0] != '1.11':
                    raise ValueError(f'Unexpected JDF version for {line[0]}')
                if not (date(line[13]) <= start and end <= date(line[14])):
                    raise ValueError(f'Line {line[0]} does not cover the requested dates')
                found[line[0]] = {name: records(batch, name) for name in
                                  ('Zastavky', 'Zaslinky', 'Spoje', 'Zasspoje', 'Pevnykod', 'Caskody')}
    if set(found) != set(LINES):
        raise ValueError(f'Missing MHD lines: {set(LINES) - set(found)}')

    trips = []
    services = {}
    rows = []
    for line_no, tables in sorted(found.items()):
        names = {r[0]: ', '.join(part for part in r[1:4] if part) for r in tables['Zastavky']}
        local_stops = {r[0] for r in tables['Zastavky'] if r[1] == 'ZŠ Komenského'}
        if len(local_stops) != 1:
            raise ValueError(f'Unexpected school stop mapping on {line_no}')
        tariff_names = {r[1]: names[r[3]] for r in tables['Zaslinky']}
        tariffs = {r[1] for r in tables['Zaslinky'] if r[3] in local_stops}
        codebook = {r[0]: r[1] for r in tables['Pevnykod']}
        trip_codes = {r[1]: tuple(codebook[c] for c in r[2:12] if c) for r in tables['Spoje']}
        time_codes = defaultdict(list)
        for r in tables['Caskody']:
            if r[4] and r[4] not in ('1', '4'):
                raise ValueError(f'Unsupported time code {r[4]} on {line_no}')
            if r[4]:
                time_codes[r[1]].append((r[4], date(r[5]), date(r[6] or r[5])))
        by_trip = defaultdict(list)
        all_trip_stops = defaultdict(list)
        for r in tables['Zasspoje']:
            if r[10].isdigit() or r[11].isdigit():
                all_trip_stops[r[1]].append(r)
            if r[2] in tariffs and r[11].isdigit():
                by_trip[r[1]].append(r)
        for number, departures in sorted(by_trip.items(), key=lambda x: int(x[0])):
            trip_id = f'CISJDF-{line_no}-{number}'
            service_id = trip_id
            codes = trip_codes[number]
            active = {}
            day = start
            while day <= end:
                if active_on(day, codes, time_codes[number]):
                    active[day.strftime('%Y%m%d')] = 1
                day += dt.timedelta(days=1)
            services[service_id] = {
                'start': start.strftime('%Y%m%d'), 'end': end.strftime('%Y%m%d'),
                'days': [0] * 7, 'exceptions': active,
            }
            index = len(trips)
            ordered = sorted(all_trip_stops[number], key=lambda r: int(r[2]),
                             reverse=int(number) % 2 == 0)
            if not ordered:
                raise ValueError(f'No terminal stop for {trip_id}')
            destination = tariff_names[ordered[-1][2]]
            trips.append([trip_id, service_id, LINES[line_no], 3, destination])
            for r in departures:
                hhmm = r[11]
                if len(hhmm) != 4 or int(hhmm[2:]) >= 60:
                    raise ValueError(f'Invalid departure time on {line_no}: {hhmm}')
                seconds = int(hhmm[:2]) * 3600 + int(hhmm[2:]) * 60
                rows.append([seconds, index, f'CISJDF-{line_no}-{r[3]}'])
    rows.sort()
    if len(rows) != 121:
        raise ValueError(f'Expected 121 scoped MHD stop times, got {len(rows)}')
    return {
        'stop': STOP, 'source_url': URL, 'archive_sha256': archive_sha,
        'valid_from': start.isoformat(), 'valid_to': end.isoformat(),
        'lines': sorted(LINES), 'rows': rows, 'trips': trips, 'services': services,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = extract(args.archive, dt.date(2026, 11, 21), dt.date(2026, 12, 12))
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n')
    print(json.dumps({'rows': len(result['rows']), 'trips': len(result['trips']),
                      'services': len(result['services']), 'source_sha256': result['archive_sha256']}))


if __name__ == '__main__':
    main()
