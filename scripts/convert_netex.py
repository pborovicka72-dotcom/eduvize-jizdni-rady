#!/usr/bin/env python3
"""Build a staged Eduvize departure feed from official CIS JŘ NeTEx archives.

This is an offline candidate builder. It does not deploy or change TEST.
"""
import argparse
import collections
import datetime as dt
import gzip
import hashlib
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import stop_names
from stop_names import StopNameResolver

N = '{http://www.netex.org.uk/netex}'
MODES = {'bus': 3, 'trolleyBus': 11, 'tram': 0, 'metro': 1,
         'rail': 2, 'cableway': 5, 'funicular': 7, 'water': 4}


def child(element, tag):
    return element.find(N + tag) if element is not None else None


def value(element, tag, default=''):
    node = child(element, tag)
    return (node.text or '').strip() if node is not None else default


def ref(element, tag):
    node = child(element, tag)
    return node.attrib.get('ref', '') if node is not None else ''


def date(s):
    return dt.date.fromisoformat(s[:10])


def seconds(s, offset='0'):
    h, m, sec = map(int, s.split(':'))
    return 86400 * int(offset or 0) + h * 3600 + m * 60 + sec


def calendar(root):
    periods = {}
    for node in root.iter(N + 'UicOperatingPeriod'):
        start, end, bits = value(node, 'FromDate'), value(node, 'ToDate'), value(node, 'ValidDayBits')
        if not start or not end or not bits:
            raise ValueError('Incomplete UIC operating period')
        if (date(end) - date(start)).days + 1 != len(bits) or set(bits) - {'0', '1'}:
            raise ValueError('Invalid UIC operating period bits')
        periods[node.attrib['id']] = (date(start), bits)
    assignments = collections.defaultdict(list)
    for node in root.iter(N + 'DayTypeAssignment'):
        assignments[ref(node, 'DayTypeRef')].append((ref(node, 'OperatingPeriodRef'),
                                                     value(node, 'isAvailable', 'true') == 'true'))
    result = {}
    for daytype, assigned in assignments.items():
        active = set()
        for period_ref, available in assigned:
            if period_ref not in periods:
                raise ValueError('Unresolved operating period')
            start, bits = periods[period_ref]
            days = {start + dt.timedelta(days=i) for i, bit in enumerate(bits) if bit == '1'}
            if available:
                active.update(days)
            else:
                active.difference_update(days)
        result[daytype] = sorted(active)
    return result


def parse_xml(raw, filename, resolver=None, valid_window=None):
    root = ET.fromstring(raw)
    if root.tag != N + 'PublicationDelivery':
        raise ValueError('Unexpected NeTEx root: ' + filename)
    places = {node.attrib['id']: value(node, 'Name') for node in root.iter(N + 'StopPlace')}
    if resolver and 'CISJR-JDF' in filename:
        source_lines = list(root.iter(N + 'Line'))
        if len(source_lines) != 1:
            raise ValueError('Expected one JDF line per NeTEx batch: ' + filename)
        line_code = value(source_lines[0], 'PublicCode')
        if not line_code:
            raise ValueError('JDF line lacks public code: ' + filename)
        line_type = ''
        for item in source_lines[0].iter(N + 'KeyValue'):
            if value(item, 'Key') == 'JdfLineType':
                line_type = value(item, 'Value')
                break
        city = resolver.city_for_line(line_code, ref(source_lines[0], 'OperatorRef'), line_type)
        places = {stop_id: resolver.resolve(name, line_code, city)
                  for stop_id, name in places.items()}
    if resolver:
        places = {stop_id: resolver.alias(name) for stop_id, name in places.items()}
    scheduled = {}
    for node in root.iter(N + 'PassengerStopAssignment'):
        name = places.get(ref(node, 'StopPlaceRef'))
        if name:
            scheduled[ref(node, 'ScheduledStopPointRef')] = name
    # Some rail files name a ScheduledStopPoint but omit its assignment.
    for node in root.iter(N + 'ScheduledStopPoint'):
        raw_name = value(node, 'Name')
        scheduled.setdefault(node.attrib['id'], resolver.alias(raw_name) if resolver else raw_name)
    lines = {}
    for node in root.iter(N + 'Line'):
        lines[node.attrib['id']] = (value(node, 'ShortName') or value(node, 'PublicCode') or value(node, 'Name'),
                                     value(node, 'TransportMode'))
    points = {}
    for node in root.iter(N + 'ServiceJourneyPattern'):
        pattern = []
        for point in node.iter(N + 'StopPointInJourneyPattern'):
            scheduled_id = ref(point, 'ScheduledStopPointRef')
            pattern.append((point.attrib['id'], scheduled.get(scheduled_id, ''),
                            scheduled_id, value(point, 'ForBoarding', 'true') != 'false'))
        route_view = child(node, 'RouteView')
        points[node.attrib['id']] = (ref(route_view, 'LineRef'), {p[0]: p for p in pattern})
    daytypes = calendar(root)
    for journey in root.iter(N + 'ServiceJourney'):
        jid = journey.attrib['id']
        pattern_ref = ref(journey, 'ServiceJourneyPatternRef')
        if pattern_ref not in points:
            raise ValueError('Unresolved journey pattern: ' + filename)
        line_ref, pattern = points[pattern_ref]
        if line_ref not in lines:
            raise ValueError('Unresolved line: ' + filename)
        line, line_mode = lines[line_ref]
        mode = value(journey, 'TransportMode') or line_mode
        if mode not in MODES:
            raise ValueError('Unknown transport mode ' + mode)
        days = set()
        for dayref in journey.iter(N + 'DayTypeRef'):
            key = dayref.attrib['ref']
            if key not in daytypes:
                raise ValueError('Unresolved service day type: ' + filename)
            days.update(daytypes[key])
        if valid_window:
            start, end = valid_window
            days = {day for day in days if start <= day <= end}
        if not days:
            continue
        stop_times = []
        passing = child(journey, 'passingTimes')
        if passing is None:
            raise ValueError('Journey without passing times: ' + filename)
        for passing_time in passing.findall(N + 'TimetabledPassingTime'):
            point_ref = ref(passing_time, 'StopPointInJourneyPatternRef')
            if point_ref not in pattern:
                raise ValueError('Unresolved stop point: ' + filename)
            _, name, stop_id, board = pattern[point_ref]
            if not name:
                raise ValueError('Unnamed stop: ' + filename)
            departure = value(passing_time, 'DepartureTime')
            arrival = value(passing_time, 'ArrivalTime')
            clock = departure or arrival
            if not clock:
                # Rail paths also include operational points the train passes
                # without a published passenger time.
                continue
            offset = value(passing_time, 'DepartureDayOffset') if departure else value(passing_time, 'ArrivalDayOffset')
            stop_times.append((name, stop_id, seconds(clock, offset), board and bool(departure)))
        if len(stop_times) < 2:
            continue
        yield {'id': jid, 'version': int(journey.attrib.get('version', '1')),
               'line': line, 'mode': MODES[mode], 'terminal': stop_times[-1][0],
               'days': sorted(d.isoformat() for d in days), 'stops': stop_times}


def selected_train_files(paths):
    """Newest NeTEx ServiceJourney version wins across annual and monthly batches."""
    chosen = {}
    for archive_path in paths:
        with zipfile.ZipFile(archive_path) as archive:
            for name in archive.namelist():
                raw = archive.read(name)
                root = ET.fromstring(raw)
                journeys = list(root.iter(N + 'ServiceJourney'))
                if len(journeys) != 1:
                    raise ValueError('Unexpected train batch size: ' + name)
                journey = journeys[0]
                jid, version = journey.attrib['id'], int(journey.attrib.get('version', '1'))
                previous = chosen.get(jid)
                if previous is None or version > previous[0]:
                    chosen[jid] = (version, archive_path, name, hashlib.sha256(raw).hexdigest())
                elif version == previous[0] and hashlib.sha256(raw).hexdigest() != previous[3]:
                    raise ValueError('Conflicting same-version railway updates: ' + jid)
    return {(path, name) for _, path, name, _ in chosen.values()}


def publication_date(paths):
    dates = []
    for path in paths:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                match = re.search(r'_([0-9]{8})\.xml$', name)
                if match:
                    dates.append(dt.datetime.strptime(match.group(1), '%Y%m%d').date())
    if not dates:
        raise ValueError('No dated official NeTEx batches')
    return max(dates)


def convert(road, urban, trains, output, coordinates_catalog=None):
    if coordinates_catalog is None:
        raise ValueError('A frozen stop catalog is required for nationwide name resolution')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    archives = [Path(road), Path(urban)] + [Path(p) for p in trains]
    train_files = selected_train_files(archives[2:])
    resolver = StopNameResolver(coordinates_catalog)
    resolver.build_city_index(archives[:2])
    db = sqlite3.connect(str(output / 'build.sqlite'))
    db.execute('CREATE TABLE times(bucket TEXT,name TEXT,clock INT,trip TEXT,stop TEXT)')
    db.execute('CREATE TABLE trips(id TEXT PRIMARY KEY,service TEXT,line TEXT,mode INT,terminal TEXT)')
    db.execute('CREATE TABLE services(id TEXT PRIMARY KEY,body TEXT)')
    service_cache = {}
    stops = set()
    counts = collections.Counter()
    for archive_path in archives:
        with zipfile.ZipFile(archive_path) as archive:
            for index, name in enumerate(archive.namelist(), 1):
                if archive_path in archives[2:] and (archive_path, name) not in train_files:
                    continue
                window = None
                if archive_path in archives[:2]:
                    window = resolver.line_windows.get((archive_path.name, name))
                    if window is None:
                        continue
                for trip in parse_xml(archive.read(name), name, resolver, window):
                    unique = hashlib.sha256((name + '\0' + trip['id']).encode()).hexdigest()[:24]
                    active = trip['days']
                    service = hashlib.sha256('\n'.join(active).encode()).hexdigest()[:24]
                    if service not in service_cache:
                        body = {'start': active[0].replace('-', ''), 'end': active[-1].replace('-', ''),
                                'days': [0] * 7,
                                'exceptions': {day.replace('-', ''): 1 for day in active}}
                        service_cache[service] = body
                        db.execute('INSERT INTO services VALUES (?,?)', (service, json.dumps(body, separators=(',', ':'))))
                    db.execute('INSERT INTO trips VALUES (?,?,?,?,?)',
                               (unique, service, trip['line'], trip['mode'], trip['terminal']))
                    for stop_name, stop_id, clock, board in trip['stops']:
                        stops.add(stop_name)
                        if board:
                            key = hashlib.sha256(stop_name.encode()).hexdigest()[:2]
                            db.execute('INSERT INTO times VALUES (?,?,?,?,?)',
                                       (key, stop_name, clock, unique, stop_id))
                            counts['departures'] += 1
                    counts['journeys'] += 1
                if index % 100 == 0:
                    db.commit()
        print(archive_path.name, dict(counts), flush=True)
    db.commit()
    db.execute('CREATE INDEX times_bucket ON times(bucket,clock)')
    db.commit()
    (output / 'shards').mkdir()
    version = 'data-' + publication_date(archives).isoformat()
    base = {'schemaVersion': 1, 'source': 'cisjr_netex', 'feed_version': version,
            'generated_at': version[5:] + 'T00:00:00Z'}
    for bucket in range(256):
        key = f'{bucket:02x}'
        schedule = {name: [] for name in stops if hashlib.sha256(name.encode()).hexdigest()[:2] == key}
        trips = []
        services = {}
        indices = {}
        for name, clock, trip_id, stop_id in db.execute('SELECT name,clock,trip,stop FROM times WHERE bucket=? ORDER BY clock', (key,)):
            if trip_id not in indices:
                service, line, mode, terminal = db.execute('SELECT service,line,mode,terminal FROM trips WHERE id=?', (trip_id,)).fetchone()
                indices[trip_id] = len(trips)
                trips.append([trip_id, service, line, mode, terminal])
                if service not in services:
                    services[service] = json.loads(db.execute('SELECT body FROM services WHERE id=?', (service,)).fetchone()[0])
            schedule[name].append([clock, indices[trip_id], stop_id])
        payload = dict(base, stops=schedule, trips=trips, services=services)
        (output / 'shards' / (key + '.json.gz')).write_bytes(gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode(), mtime=0))
    coordinates = {}
    if coordinates_catalog:
        previous = json.loads(Path(coordinates_catalog).read_text())
        coordinates = {name: points for name, points in previous.get('coordinates', {}).items()
                       if name in stops and isinstance(points, list)}
    (output / 'stops.json').write_text(json.dumps({'stops': sorted(stops), 'coordinates': coordinates}, ensure_ascii=False))
    digest = hashlib.sha256()
    digest.update(hashlib.sha256(Path(__file__).read_bytes()).digest())
    digest.update(hashlib.sha256(Path(stop_names.__file__).read_bytes()).digest())
    if coordinates_catalog:
        digest.update(hashlib.sha256(Path(coordinates_catalog).read_bytes()).digest())
    for path in archives:
        with path.open('rb') as stream:
            digest.update(bytes.fromhex(hashlib.sha256(stream.read()).hexdigest()))
    source_sha = digest.hexdigest()
    payload_sha = hashlib.sha256()
    for name in ['stops.json'] + [f'shards/{key:02x}.json.gz' for key in range(256)]:
        path = output / name
        payload_sha.update(name.encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    manifest = dict(base, generation_id=source_sha, source_sha256=source_sha,
                    payload_sha256=payload_sha.hexdigest(), stop_count=len(stops),
                    stop_times=counts['departures'], journeys=counts['journeys'],
                    geocoded_stop_names=len(coordinates),
                    stop_name_resolution=dict(resolver.stats) if resolver else {},
                    attribution='CIS JŘ · Ministerstvo dopravy',
                    url='https://portal.cisjr.cz/pub/netex/',
                    deployment_ready=False,
                    validation_blockers=['unqualified MHD stop names require a nationwide city crosswalk',
                                         'automatic official refresh and source parity have not been installed'],
                    source_archives=[p.name for p in archives])
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2))
    db.close()
    (output / 'build.sqlite').unlink()
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--road', required=True)
    parser.add_argument('--urban', required=True)
    parser.add_argument('--train', required=True, nargs='+')
    parser.add_argument('--output', required=True)
    parser.add_argument('--coordinates-catalog')
    args = parser.parse_args()
    convert(args.road, args.urban, args.train, args.output, args.coordinates_catalog)


if __name__ == '__main__':
    main()
