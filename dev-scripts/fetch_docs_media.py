"""Download the docs-site videos from the GitHub release "docs-media" of the private media repo.

Videos are kept out of git on purpose: pyRevit clones the whole repository on every
install and update, so committed video would be downloaded by every office PC. They live in
the release "docs-media" of the PRIVATE repo omarabdelazizeng-sketch/Bainona-EG-media (the
team video studio), so they stay private when this repo is public. Reading them needs a `gh`
account with access to that repo.

Release asset "<tool>--<file>.mp4" is saved as docs-site/assets/videos/<tool>/<file>.mp4
(that folder is git-ignored). Files already present with the same size are skipped.

Usage (CPython 3, needs the GitHub CLI `gh` signed in):
    python dev-scripts/fetch_docs_media.py            # download missing files
    python dev-scripts/fetch_docs_media.py --force    # download everything again
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

MEDIA_REPO = 'omarabdelazizeng-sketch/Bainona-EG-media'
RELEASE_TAG = 'docs-media'
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO_ROOT = os.path.join(REPO_ROOT, 'docs-site', 'assets', 'videos')


def _assets():
    out = subprocess.check_output(
        ['gh', 'release', 'view', RELEASE_TAG, '--repo', MEDIA_REPO, '--json', 'assets'], cwd=REPO_ROOT)
    return json.loads(out.decode('utf-8'))['assets']


def _target(name):
    if '--' not in name:
        return None
    tool, filename = name.split('--', 1)
    return os.path.join(VIDEO_ROOT, tool, filename)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--force', action='store_true', help='download files that are already present')
    args = parser.parse_args()

    wanted = []
    for asset in _assets():
        target = _target(asset['name'])
        if target is None:
            print('skip (name has no "<tool>--"): {0}'.format(asset['name']))
            continue
        if not args.force and os.path.isfile(target) and os.path.getsize(target) == asset['size']:
            print('present: {0}'.format(os.path.relpath(target, REPO_ROOT)))
            continue
        wanted.append((asset['name'], target))

    if not wanted:
        print('All docs media present.')
        return 0

    tmp = tempfile.mkdtemp(prefix='docs-media-')
    try:
        for name, target in wanted:
            subprocess.check_call(
                ['gh', 'release', 'download', RELEASE_TAG, '--repo', MEDIA_REPO,
                 '--pattern', name, '--dir', tmp, '--clobber'],
                cwd=REPO_ROOT)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.move(os.path.join(tmp, name), target)
            print('downloaded: {0}'.format(os.path.relpath(target, REPO_ROOT)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
