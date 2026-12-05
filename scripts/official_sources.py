#!/usr/bin/env python3
"""Discover and cache only official CIS JŘ NeTEx source archives."""
import argparse
import hashlib
import html.parser
import json
import os
import re
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

BASE = 'https://portal.cisjr.cz/pub/netex/'
ROAD = 'NeTEx_VerejnaLinkovaDoprava.zip'
URBAN = 'NeTEx_DrahyMestske.zip'
TRAIN = re.compile(r'NeTEx_GVD(\d{4})\.zip')
UPDATE = re.compile(r'NeTEx_GVD(\d{4})_updates_(\d{4})-(\d{2})\.zip')


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = set()

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            href = dict(attrs).get('href', '')
            name = urllib.parse.unquote(href.rsplit('/', 1)[-1])
            if re.fullmatch(r'[A-Za-z0-9_.-]+', name):
                self.names.add(name)


def discover(html):
    links = Links()
    links.feed(html)
    if ROAD not in links.names or URBAN not in links.names:
        raise ValueError('Official road or urban rail archive absent')
    years = sorted({int(m.group(1)) for name in links.names if (m := TRAIN.fullmatch(name))})
    if not years:
        raise ValueError('No official railway base archive')
    years = years[-2:]
    railway = []
    for year in years:
        base = f'NeTEx_GVD{year}.zip'
        railway.append(base)
        railway.extend(sorted(name for name in links.names
                              if (m := UPDATE.fullmatch(name)) and int(m.group(1)) == year))
    return [ROAD, URBAN] + railway


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def request(url, method='GET'):
    if not url.startswith(BASE) or urllib.parse.urlsplit(url).hostname != 'portal.cisjr.cz':
        raise ValueError('Non-official URL')
    return urllib.request.Request(url, method=method,
                                  headers={'User-Agent': 'Eduvize-CISJR-national-import/1'})


def fetch(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(request(BASE), timeout=45) as response:
        names = discover(response.read(1024 * 1024).decode('utf-8'))
    state_path = root / 'source-state.json'
    try:
        state = json.loads(state_path.read_text())
    except FileNotFoundError:
        state = {}
    downloaded = {}
    for name in names:
        url = BASE + name
        with urllib.request.urlopen(request(url, 'HEAD'), timeout=30) as response:
            size = int(response.headers.get('Content-Length', '0'))
            stamp = response.headers.get('Last-Modified', '')
        if not 1000 < size < 1024 * 1024 * 1024 or not stamp:
            raise ValueError('Unexpected archive metadata: ' + name)
        path = root / name
        previous = state.get(name, {})
        if (path.is_file() and path.stat().st_size == size
                and previous.get('size') == size and previous.get('last_modified') == stamp
                and previous.get('sha256') == sha256(path)):
            downloaded[name] = previous
            continue
        temp = root / ('.' + name + '.' + os.urandom(6).hex())
        digest = hashlib.sha256()
        total = 0
        try:
            with urllib.request.urlopen(request(url), timeout=120) as response, temp.open('xb') as out:
                for block in iter(lambda: response.read(1024 * 1024), b''):
                    total += len(block)
                    if total > size + 1024 * 1024:
                        raise ValueError('Archive exceeds declared size: ' + name)
                    digest.update(block)
                    out.write(block)
                out.flush()
                os.fsync(out.fileno())
            if total != size:
                raise ValueError('Archive size mismatch: ' + name)
            with zipfile.ZipFile(temp) as archive:
                if archive.testzip() is not None:
                    raise ValueError('Archive CRC mismatch: ' + name)
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()
        downloaded[name] = {'size': size, 'last_modified': stamp,
                            'sha256': digest.hexdigest(), 'url': url}
    temp_state = root / ('.source-state-' + os.urandom(6).hex())
    with temp_state.open('x') as stream:
        stream.write(json.dumps(downloaded, sort_keys=True, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp_state, state_path)
    return names, downloaded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    names, state = fetch(args.root)
    print(json.dumps({'archives': names, 'sha256': {n: state[n]['sha256'] for n in names}}))


if __name__ == '__main__':
    main()
