#!/usr/bin/env python3
"""Put a branch on the "Revit bench" so it can be tested BEFORE it is merged.

The bench is this repository's main checkout (the first entry of
`git worktree list`). pyRevit loads Bainona-EG from that folder, so whatever
commit it has checked out is what Revit runs. Work happens in worktrees; to
try a branch in Revit, put its commit on the bench, test, then put main back.

    py -3 dev-scripts/revit_bench.py status
    py -3 dev-scripts/revit_bench.py <branch>     # test that branch in Revit
    py -3 dev-scripts/revit_bench.py main         # back to normal

A branch is placed as a detached checkout, because git does not allow the same
branch to be checked out in two worktrees. The bench is never changed while it
has tracked edits. Only committed work reaches the bench, so commit first.
"""

from __future__ import print_function

import os
import shutil
import subprocess
import sys

DEFAULT_BRANCH = 'main'
LIB_PATH = 'Bainona-EG.extension/lib'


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


def resolve(bench, branch):
    """Commit to test: the local branch (worktrees share it, unpushed commits included), else origin/<branch>."""
    local = git(['rev-parse', '--verify', '--quiet', 'refs/heads/' + branch], bench, check=False)
    if local:
        return local, branch
    git(['fetch', '--quiet', 'origin', branch], bench, check=False)
    remote = git(['rev-parse', '--verify', '--quiet', 'refs/remotes/origin/' + branch], bench, check=False)
    if remote:
        return remote, 'origin/' + branch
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
    branch = git(['branch', '--show-current'], bench) or '(detached)'
    head = git(['log', '-1', '--format=%h %s'], bench)
    return '{0}  {1}'.format(branch, head)


def lib_changed(bench, commit):
    base = git(['merge-base', 'origin/' + DEFAULT_BRANCH, commit], bench, check=False)
    if not base:
        return False
    return bool(git(['diff', '--name-only', base, commit, '--', LIB_PATH], bench))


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
    git(['fetch', '--quiet', 'origin', DEFAULT_BRANCH], bench)
    git(['switch', '--quiet', DEFAULT_BRANCH], bench)
    git(['merge', '--ff-only', '--quiet', 'origin/' + DEFAULT_BRANCH], bench)
    print('Revit bench is back on {0}: {1}'.format(DEFAULT_BRANCH, describe(bench)))
    print('Next: pyRevit -> Reload (full Revit restart if lib/ changed since your test).')


def cmd_branch(repo, branch):
    bench = bench_path(repo)
    if tracked_changes(bench):
        raise BenchError('The bench has uncommitted edits; sort them out first:\n' + tracked_changes(bench))
    commit, source = resolve(bench, branch)
    wt_path, dirty = uncommitted_in_worktree(repo, branch)
    git(['switch', '--quiet', '--detach', commit], bench)
    print('Revit bench now runs {0} at {1}'.format(source, describe(bench)))
    print('  bench folder: {0}'.format(bench))
    if dirty:
        print('  WARNING: {0} has uncommitted changes that are NOT on the bench:\n{1}'.format(wt_path, dirty))
    if pyrevit_loads(bench) is False:
        print('  WARNING: pyRevit does not list this folder as an extension path, so Revit may be loading another copy.')
    if lib_changed(bench, commit):
        print('Next: CLOSE REVIT COMPLETELY and reopen (shared lib/ changed; a Reload keeps the old code).')
    else:
        print('Next: pyRevit -> Reload.')
    print('When done:  py -3 dev-scripts/revit_bench.py main')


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
