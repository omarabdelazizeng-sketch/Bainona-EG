#!/usr/bin/env python3
"""Put a branch on the "Revit bench" so it can be tested BEFORE it is merged.

The bench is this repository's main checkout (the first entry of
`git worktree list`). pyRevit loads Bainona-EG from that folder, so whatever
commit it has checked out is what Revit runs. Work happens in worktrees; to
try a branch in Revit, put its commit on the bench, test, then put main back.

    py -3 dev-scripts/revit_bench.py status
    py -3 dev-scripts/revit_bench.py <branch>     # test that branch in Revit
    py -3 dev-scripts/revit_bench.py origin/<branch>   # test GitHub's copy, not the local branch
    py -3 dev-scripts/revit_bench.py main         # back to normal

A branch is placed as a detached checkout, because git does not allow the same
branch to be checked out in two worktrees. The bench is never changed while it
has tracked edits. Only committed work reaches the bench, so commit first.

On a PC that cannot reach GitHub, a branch that another machine fetched into this
repository in the last few hours is trusted, and its age is printed.
"""

from __future__ import print_function

import os
import shutil
import subprocess
import sys
import time

DEFAULT_BRANCH = 'main'
LIB_PATH = 'Bainona-EG.extension/lib'
SYNC_MAX_AGE_HOURS = 12
SYNC_HINT = 'If this PC cannot reach GitHub, run a plain "git fetch origin" in the bench folder ({0}) from a PC that can.'


class BenchError(Exception):
    pass


def git(args, cwd, check=True):
    result = subprocess.run(['git'] + list(args), cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, universal_newlines=True)
    if check and result.returncode != 0:
        raise BenchError('git {0} failed: {1}'.format(' '.join(args), result.stderr.strip()))
    return result.stdout.strip()


def worktrees(repo):
    """[(path, branch or None)] from `git worktree list --porcelain`; first = main checkout."""
    items, path, branch = [], None, None
    for line in git(['worktree', 'list', '--porcelain'], repo).splitlines() + ['']:
        if line.startswith('worktree '):
            path, branch = line[len('worktree '):], None
        elif line.startswith('branch '):
            branch = line[len('branch '):].replace('refs/heads/', '', 1)
        elif not line and path:
            items.append((os.path.normpath(path), branch))
            path = None
    return items


def bench_path(repo):
    return worktrees(repo)[0][0]


def tracked_changes(path):
    return git(['status', '--porcelain', '--untracked-files=no'], path)


def _is_ancestor(bench, older, newer):
    return subprocess.run(['git', 'merge-base', '--is-ancestor', older, newer], cwd=bench,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode == 0


def fetch(bench, branch):
    """Fetch origin/<branch>; '' if it worked, else git's error."""
    # Without --no-write-fetch-head a failed fetch empties FETCH_HEAD, which recent_sync() reads.
    # LC_ALL=C: recent_sync() looks for git's English message, and git may be translated.
    result = subprocess.run(['git', 'fetch', '--quiet', '--no-write-fetch-head', 'origin', branch], cwd=bench,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                            env=dict(os.environ, LC_ALL='C'))
    return '' if result.returncode == 0 else result.stderr.strip() or 'git fetch failed'


def recent_sync(bench, branch, error):
    """'synced 5 min ago' if the last fetch into the bench brought origin/<branch> as it is now, else ''.

    `error` is why our own fetch failed: if GitHub answered that the branch is gone, no sync counts.
    Only a plain `git fetch` run in the bench folder counts: each worktree has its own FETCH_HEAD, and
    `--append` keeps old lines and makes them look new (the age is that of the whole file).
    """
    if "couldn't find remote ref" in error:
        return ''
    commit = git(['rev-parse', '--verify', '--quiet', 'refs/remotes/origin/' + branch], bench, check=False)
    path = os.path.join(bench, git(['rev-parse', '--git-path', 'FETCH_HEAD'], bench))
    if not commit or not os.path.isfile(path):
        return ''
    minutes = int((time.time() - os.path.getmtime(path)) / 60)
    if minutes > SYNC_MAX_AGE_HOURS * 60:
        return ''
    with open(path) as handle:
        if not any(line.startswith(commit) and "\tbranch '{0}' of ".format(branch) in line for line in handle):
            return ''
    return 'synced {0} min ago'.format(minutes) if minutes < 60 else 'synced {0} h ago'.format(minutes // 60)


def resolve(bench, branch):
    """(commit, label, warning) to test.

    The local branch wins (worktrees share it, so unpushed commits are testable); the warning
    says when the pushed branch holds commits the local one lacks. `origin/<branch>` asks for the
    pushed copy. That copy needs a fetch that worked, here or in a recent sync, so a stale cached
    origin/<branch> is never tested by mistake.
    """
    local = ''
    if branch.startswith('origin/'):
        branch = branch[len('origin/'):]
    else:
        local = git(['rev-parse', '--verify', '--quiet', 'refs/heads/' + branch], bench, check=False)
    error = fetch(bench, branch)
    synced = recent_sync(bench, branch, error) if error else ''
    remote = git(['rev-parse', '--verify', '--quiet', 'refs/remotes/origin/' + branch], bench, check=False)
    if local:
        warning = ''
        if error and not synced:
            warning = 'could not fetch origin/{0}, so the local branch was not compared with GitHub'.format(branch)
        elif remote and remote != local and not _is_ancestor(bench, remote, local):
            warning = ('origin/{0} has commits the local branch does not (local {1}, origin {2}); '
                       'pull them into the worktree if they belong in this test, or test the GitHub copy:  '
                       'py -3 dev-scripts/revit_bench.py origin/{0}'.format(branch, local[:7], remote[:7]))
        note = ' (local branch, compared with the GitHub copy {0})'.format(synced) if synced else ''
        return local, branch + note, warning
    if error and not synced:
        if remote:
            raise BenchError('Could not fetch origin/{0} ({1}); refusing to test the possibly stale cached '
                             'copy. {2}'.format(branch, error, SYNC_HINT.format(bench)))
        raise BenchError('No local branch {0!r}, and fetching it from origin failed: {1}'.format(branch, error))
    if remote:
        return remote, 'origin/' + branch + (' ({0})'.format(synced) if synced else ''), ''
    raise BenchError('No branch named {0!r}, locally or on origin.'.format(branch))


def pyrevit_loads(bench):
    """True/False if the pyRevit CLI says whether it loads the bench folder; None if it cannot tell."""
    exe = shutil.which('pyrevit')
    if not exe:
        return None
    try:
        out = subprocess.run([exe, 'extensions', 'paths'], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    paths = [os.path.normcase(os.path.normpath(l.strip())) for l in out.splitlines() if ':' in l]
    return os.path.normcase(os.path.normpath(bench)) in paths


def describe(bench):
    branch = git(['branch', '--show-current'], bench)
    if not branch:
        names = git(['for-each-ref', '--points-at', 'HEAD', '--format=%(refname:short)', 'refs/heads'],
                    bench, check=False)
        branch = '(detached{0})'.format(', = ' + ', '.join(names.split()) if names else '')
    head = git(['log', '-1', '--format=%h %s'], bench)
    return '{0}  {1}'.format(branch, head)


def lib_differs(bench, older, newer):
    if not older:
        return False
    return bool(git(['diff', '--name-only', older, newer, '--', LIB_PATH], bench, check=False))


def lib_changed(bench, commit, previous=None):
    """Restart needed: lib/ differs from what Revit last loaded (previous bench HEAD) or from main's base."""
    if lib_differs(bench, previous, commit):
        return True
    base = git(['merge-base', 'origin/' + DEFAULT_BRANCH, commit], bench, check=False)
    return lib_differs(bench, base, commit)


def uncommitted_in_worktree(repo, branch):
    for path, wt_branch in worktrees(repo)[1:]:
        if wt_branch == branch and os.path.isdir(path):
            return path, tracked_changes(path) or git(['status', '--porcelain'], path)
    return None, ''


def cmd_status(repo):
    bench = bench_path(repo)
    print('Revit bench: {0}'.format(bench))
    print('  on: {0}'.format(describe(bench)))
    loads = pyrevit_loads(bench)
    if loads is False:
        print('  WARNING: pyRevit does not list this folder as an extension path, so Revit may be loading another copy.')
    if tracked_changes(bench):
        print('  has uncommitted tracked edits:\n' + tracked_changes(bench))


def cmd_main(repo):
    bench = bench_path(repo)
    if tracked_changes(bench):
        raise BenchError('The bench has uncommitted edits; sort them out first:\n' + tracked_changes(bench))
    previous = git(['rev-parse', 'HEAD'], bench)
    error = fetch(bench, DEFAULT_BRANCH)
    synced = recent_sync(bench, DEFAULT_BRANCH, error) if error else ''
    if error and not synced:
        raise BenchError('Could not fetch origin/{0} ({1}). {2}'.format(
            DEFAULT_BRANCH, error, SYNC_HINT.format(bench)))
    git(['switch', '--quiet', DEFAULT_BRANCH], bench)
    try:
        git(['merge', '--ff-only', '--quiet', 'origin/' + DEFAULT_BRANCH], bench)
    except BenchError as ex:
        restart = (' Revit is now on a different lib/ than it loaded: CLOSE REVIT COMPLETELY and reopen.'
                   if lib_differs(bench, previous, 'HEAD') else '')
        raise BenchError('The bench is on local {0} but could NOT be updated to origin/{0} (local {0} has '
                         'commits GitHub does not): {1}{2}'.format(DEFAULT_BRANCH, ex, restart))
    print('Revit bench is back on {0}{1}: {2}'.format(
        DEFAULT_BRANCH, ' (GitHub copy {0})'.format(synced) if synced else '', describe(bench)))
    if lib_differs(bench, previous, 'HEAD'):
        print('Next: CLOSE REVIT COMPLETELY and reopen (shared lib/ differs from what was loaded).')
    else:
        print('Next: pyRevit -> Reload.')


def cmd_branch(repo, branch):
    bench = bench_path(repo)
    if tracked_changes(bench):
        raise BenchError('The bench has uncommitted edits; sort them out first:\n' + tracked_changes(bench))
    commit, source, warning = resolve(bench, branch)
    wt_path, dirty = uncommitted_in_worktree(repo, branch)
    previous = git(['rev-parse', 'HEAD'], bench)
    git(['switch', '--quiet', '--detach', commit], bench)
    print('Revit bench now runs {0} at {1}'.format(source, describe(bench)))
    print('  bench folder: {0}'.format(bench))
    if warning:
        print('  WARNING: ' + warning)
    if dirty:
        print('  WARNING: {0} has uncommitted changes that are NOT on the bench:\n{1}'.format(wt_path, dirty))
    if pyrevit_loads(bench) is False:
        print('  WARNING: pyRevit does not list this folder as an extension path, so Revit may be loading another copy.')
    if lib_changed(bench, commit, previous):
        print('Next: CLOSE REVIT COMPLETELY and reopen (shared lib/ changed; a Reload keeps the old code).')
    else:
        print('Next: pyRevit -> Reload.')
    print('When done, from your worktree (not the bench):  py -3 dev-scripts/revit_bench.py main')


def main(argv):
    if len(argv) != 2 or argv[1] in ('-h', '--help'):
        print(__doc__)
        return 2
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        if argv[1] == 'status':
            cmd_status(repo)
        elif argv[1] == DEFAULT_BRANCH:
            cmd_main(repo)
        else:
            cmd_branch(repo, argv[1])
    except BenchError as ex:
        print('ERROR: {0}'.format(ex))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
