"""Conservative names for CIS JŘ's line-local stops without a municipality."""
import collections
import datetime as dt
import json
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

N = '{http://www.netex.org.uk/netex}'

# Names already stored in TEST output URLs. The official road/rail/urban
# archives spell the same interchange differently; keep those saved outputs
# working while combining their departures under the existing public name.
LEGACY_INTERCHANGES = {
    'Brno hl. n.': 'Brno hlavní nádraží',
    'Brno, Hlavní nádraží': 'Brno hlavní nádraží',
    'Ostrava hl. n.': 'Ostrava hlavní nádraží',
    'Ostrava, hlavní nádraží': 'Ostrava hlavní nádraží',
    'Praha, Muzeum': 'Muzeum',
}


def key(name):
    return ''.join(c for c in unicodedata.normalize('NFKD', name.casefold()) if c.isalnum())


def formatted(name):
    return ', '.join(part.strip() for part in name.split(',') if part.strip())


class StopNameResolver:
    def __init__(self, catalog):
        baseline = json.loads(Path(catalog).read_text())
        self.canonical = collections.defaultdict(set)
        self.suffix = collections.defaultdict(set)
        self.cities = set()
        self.coordinates = baseline.get('coordinates', {})
        self.stats = collections.Counter()
        self.line_cities = {}
        self.network_cities = {}
        self.line_windows = {}
        for name in baseline['stops']:
            self.canonical[key(name)].add(name)
            parts = name.split(',')
            if len(parts) > 1:
                city = parts[0].strip()
                self.cities.add(key(city))
                for i in range(1, len(parts)):
                    self.suffix[key(','.join(parts[i:]))].add(name)

    @staticmethod
    def alias(name):
        return LEGACY_INTERCHANGES.get(name, name)

    def line_city(self, raw_names):
        votes = collections.Counter()
        for raw in set(raw_names):
            exact = self.canonical.get(key(raw), ())
            candidates = exact or self.suffix.get(key(raw), ())
            if len(candidates) == 1:
                candidate = next(iter(candidates))
                if ',' in candidate:
                    votes[candidate.split(',')[0].strip()] += 1
        if not votes:
            return None
        city, count = votes.most_common(1)[0]
        # Cross-city lines may have one matching stop in a municipality. Do not
        # prepend that municipality to every unnamed stop on such a line.
        if count >= 3 and count * 5 >= sum(votes.values()) * 4:
            return city
        return None

    def build_city_index(self, archives):
        """Infer only type-A (city) line municipalities from catalog evidence.

        A network hint needs at least two independently inferred lines from
        the same operator and 4-digit line-number prefix, with no conflict.
        """
        networks = collections.defaultdict(list)
        versions = collections.defaultdict(list)
        sequence = 0
        for path in map(Path, archives):
            with zipfile.ZipFile(path) as archive:
                for filename in archive.namelist():
                    sequence += 1
                    root = ET.fromstring(archive.read(filename))
                    lines = list(root.iter(N + 'Line'))
                    if len(lines) != 1:
                        raise ValueError('Unexpected number of JDF lines: ' + filename)
                    line = lines[0]
                    validity = line.find(N + 'ValidBetween')
                    if validity is None or validity.find(N + 'FromDate') is None or validity.find(N + 'ToDate') is None:
                        raise ValueError('JDF line lacks validity: ' + filename)
                    start = dt.date.fromisoformat(validity.find(N + 'FromDate').text[:10])
                    end = dt.date.fromisoformat(validity.find(N + 'ToDate').text[:10])
                    if start > end:
                        raise ValueError('Reversed JDF line validity: ' + filename)
                    code_node = line.find(N + 'PublicCode')
                    code = (code_node.text or '').strip() if code_node is not None else ''
                    operator_node = line.find(N + 'OperatorRef')
                    operator = operator_node.attrib.get('ref', '') if operator_node is not None else ''
                    identity = (operator, code) if code and operator else ('id', line.attrib['id'])
                    versions[identity].append((start, end, sequence, path.name, filename))
                    line_type = ''
                    for item in line.iter(N + 'KeyValue'):
                        k = item.find(N + 'Key')
                        v = item.find(N + 'Value')
                        if k is not None and k.text == 'JdfLineType':
                            line_type = (v.text or '').strip() if v is not None else ''
                            break
                    if line_type != 'A' or not code or not operator:
                        continue
                    names = [(node.find(N + 'Name').text or '').strip()
                             for node in root.iter(N + 'StopPlace') if node.find(N + 'Name') is not None]
                    city = self.line_city(names)
                    network = (operator, code[:4])
                    networks[network].append((code, city))
                    if city:
                        existing = self.line_cities.get((operator, code))
                        if existing and existing != city:
                            raise ValueError('Conflicting city hints for CIS JŘ line ' + code)
                        self.line_cities[(operator, code)] = city
        for network, lines in networks.items():
            votes = collections.Counter(city for _, city in lines if city)
            if len(votes) == 1 and sum(votes.values()) >= 2:
                self.network_cities[network] = next(iter(votes))
        self.stats['city_index_lines'] = len(self.line_cities)
        self.stats['city_index_networks'] = len(self.network_cities)
        ties = 0
        for line, batches in versions.items():
            by_start = collections.defaultdict(list)
            for batch in batches:
                by_start[batch[0]].append(batch)
            dates = sorted(by_start)
            for index, start in enumerate(dates):
                same_start = by_start[start]
                ties += len(same_start) - 1
                # The publication includes superseded JDF batches, sometimes
                # with the same validity start. The final batch in ZIP order is
                # the latest published replacement for that start date.
                _, end, _, archive_name, filename = max(same_start, key=lambda b: b[2])
                if index + 1 < len(dates):
                    end = min(end, dates[index + 1] - dt.timedelta(days=1))
                if start <= end:
                    self.line_windows[(archive_name, filename)] = (start, end)
        self.stats['jdf_lines'] = len(versions)
        self.stats['superseded_jdf_batches'] = sequence - len(self.line_windows)
        self.stats['same_start_replacements'] = ties

    def city_for_line(self, code, operator, line_type):
        if line_type != 'A':
            return None
        return self.line_cities.get((operator, code)) or self.network_cities.get((operator, code[:4]))

    def resolve(self, raw, line_code, city):
        exact = self.canonical.get(key(raw), ())
        if len(exact) == 1 and (not city or ',' not in next(iter(exact)) or next(iter(exact)).split(',')[0].strip() == city):
            self.stats['exact_catalog'] += 1
            return next(iter(exact))
        if not raw or not raw.strip():
            raise ValueError('Empty CIS JŘ stop name')
        first = raw.split(',')[0].strip()
        if city and key(first) == key(city):
            self.stats['source_city'] += 1
            return formatted(raw)
        candidates = self.suffix.get(key(raw), ())
        if len(candidates) == 1:
            self.stats['unique_suffix'] += 1
            return next(iter(candidates))
        if city:
            in_city = {name for name in candidates if name.split(',')[0].strip() == city}
            if len(in_city) == 1:
                self.stats['city_suffix'] += 1
                return next(iter(in_city))
            self.stats['inferred_city'] += 1
            return city + ', ' + formatted(raw)
        if key(first) in self.cities:
            self.stats['source_city'] += 1
            return formatted(raw)
        self.stats['line_scoped'] += 1
        return f'{formatted(raw)} · CIS {line_code}'
