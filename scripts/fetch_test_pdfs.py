import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def sources():
    manifest = ROOT / 'data/boundary_research/source_manifest.json'
    for entry in json.loads(manifest.read_text(encoding='utf-8')):
        yield entry['local_pdf'], entry['url'], entry['sha256']
    for path in sorted((ROOT / 'data/history_polls').glob('*_frame_observations.json')):
        doc = json.loads(path.read_text(encoding='utf-8'))
        yield doc['source_file'], doc['polls'][0]['pdf_url'], doc['source_sha256']


def main():
    parser = argparse.ArgumentParser(description='Fetch and verify historical PDFs for the test suite.')
    parser.add_argument('--dry-run', action='store_true', help='Check local hashes and list missing PDFs without downloading.')
    args = parser.parse_args()
    for name, url, expected in sources():
        path = ROOT / name
        missing = not path.exists()
        if missing and args.dry_run:
            print(json.dumps({'file': name, 'status': 'missing'}))
            continue
        if missing:
            with urlopen(url, timeout=60) as response:
                data = response.read()
        else:
            data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f'SHA-256 mismatch for {name}. Check the original at {url} before replacing any file.')
        if missing:
            with path.open('xb') as output:
                output.write(data)
        print(json.dumps({'file': name, 'status': 'downloaded' if missing else 'verified'}))


if __name__ == '__main__':
    main()
