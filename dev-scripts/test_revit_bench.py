#!/usr/bin/env python3
"""Offline tests for dev-scripts/revit_bench.py using throwaway git repos."""

from __future__ import print_function

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revit_bench as rb  # noqa: E402

rb.pyrevit_loads = lambda bench: None  # never call the real pyRevit CLI in tests


def run(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def head(path):
    return rb.git(['rev-parse', 'HEAD'], path)


def make_repos(root):
    origin = os.path.join(root, 'origin.git')
    bench = os.path.join(root, 'bench')
    run(['git', 'init', '--quiet', '--bare', '-b', 'main', origin], root)
    run(['git', 'clone', '--quiet', origin, bench], root)
    for key, value in (('user.name', 'Test'), ('user.email', 'test@example.invalid'),
                       ('commit.gpgsign', 'false')):
        run(['git', 'config', key, value], bench)
    os.makedirs(os.path.join(bench, 'Bainona-EG.extension', 'lib'))
    with open(os.path.join(bench, 'tool.py'), 'w') as handle:
        handle.write('v = 1\n')
    run(['git', 'add', '-A'], bench)
    run(['git', 'commit', '--quiet', '-m', 'base'], bench)
    run(['git', 'push', '--quiet', '-u', 'origin', 'main'], bench)
    worktree = os.path.join(root, 'wt')
    run(['git', 'worktree', 'add', '--quiet', '-b', 'feature/x', worktree], bench)
    with open(os.path.join(worktree, 'tool.py'), 'w') as handle:
        handle.write('v = 2\n')
    run(['git', 'commit', '--quiet', '-am', 'feature'], worktree)
    return bench, worktree


def quiet(func, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        func(*args)
    return out.getvalue()


def refused(func, *args):
    try:
        quiet(func, *args)
    except rb.BenchError as ex:
        return str(ex)
    raise AssertionError('{0}{1} should be refused'.format(func.__name__, args[1:]))


def check_offline(root, bench, worktree, good_url):
    """GitHub is unreachable from here, but another machine fetched into this repo (a sync)."""
    # On GitHub, feature/x and main both move on.
    other = os.path.join(root, 'other')
    run(['git', 'push', '--quiet', 'origin', 'feature/x'], worktree)
    run(['git', 'clone', '--quiet', good_url, other], root)
    for key, value in (('user.name', 'Test'), ('user.email', 'test@example.invalid'),
                       ('commit.gpgsign', 'false')):
        run(['git', 'config', key, value], other)
    run(['git', 'commit', '--quiet', '--allow-empty', '-m', 'main moves'], other)
    run(['git', 'push', '--quiet', 'origin', 'main'], other)
    run(['git', 'switch', '--quiet', 'feature/x'], other)
    run(['git', 'commit', '--quiet', '--allow-empty', '-m', 'review fix'], other)
    run(['git', 'push', '--quiet', 'origin', 'feature/x'], other)
    github = head(other)

    run(['git', 'fetch', '--quiet', 'origin'], bench)  # the sync
    run(['git', 'remote', 'set-url', 'origin', os.path.join(root, 'missing.git')], bench)

    # The synced copy is tested and its age printed; twice, as a failed fetch must not lose the record.
    for _ in range(2):
        out = quiet(rb.cmd_branch, worktree, 'remote/only')
        assert 'synced' in out, out
    # The local branch still wins, and the newer GitHub copy is named, with the command to test it.
    out = quiet(rb.cmd_branch, worktree, 'feature/x')
    assert head(bench) == head(worktree)
    assert 'could not fetch' not in out and 'revit_bench.py origin/feature/x' in out, out
    assert 'local branch, compared with the GitHub copy synced' in out, 'the local commit is on the bench: ' + out
    quiet(rb.cmd_branch, worktree, 'origin/feature/x')
    assert head(bench) == github, 'origin/<branch> should test the GitHub copy'
    # main is updated from the sync too, and says so.
    assert 'synced' in quiet(rb.cmd_main, worktree)
    assert head(bench) == rb.git(['rev-parse', 'origin/main'], bench) != github

    # Refused as before: a branch the sync did not bring, a ref that moved since, and an old sync.
    run(['git', 'update-ref', 'refs/remotes/origin/not/synced', 'HEAD'], bench)
    assert 'stale' in refused(rb.cmd_branch, worktree, 'not/synced')
    synced = rb.git(['rev-parse', 'origin/remote/only'], bench)
    run(['git', 'update-ref', 'refs/remotes/origin/remote/only', 'HEAD'], bench)
    assert 'stale' in refused(rb.cmd_branch, worktree, 'remote/only')
    run(['git', 'update-ref', 'refs/remotes/origin/remote/only', synced], bench)
    fetch_head = os.path.join(bench, '.git', 'FETCH_HEAD')
    old = time.time() - (rb.SYNC_MAX_AGE_HOURS + 1) * 3600
    os.utime(fetch_head, (old, old))
    assert 'stale' in refused(rb.cmd_branch, worktree, 'remote/only')
    # A sync run in a worktree is recorded there, not in the bench: refused, naming the folder to sync.
    run(['git', 'remote', 'set-url', 'origin', good_url], bench)
    run(['git', 'fetch', '--quiet', 'origin'], worktree)
    run(['git', 'remote', 'set-url', 'origin', os.path.join(root, 'missing.git')], bench)
    for message in (refused(rb.cmd_branch, worktree, 'remote/only'), refused(rb.cmd_main, worktree)):
        assert 'git fetch origin' in message and rb.bench_path(worktree) in message, message
    os.utime(fetch_head, None)

    # GitHub answers that the branch is gone: a recent sync must not hide that.
    run(['git', 'remote', 'set-url', 'origin', good_url], bench)
    run(['git', 'push', '--quiet', 'origin', '--delete', 'remote/only'], other)
    assert 'stale' in refused(rb.cmd_branch, worktree, 'remote/only')
    # The same on a PC whose git speaks another language, unless it is asked for English.
    real_run = subprocess.run

    def french_run(args, **kwargs):
        result = real_run(args, **kwargs)
        if (kwargs.get('env') or {}).get('LC_ALL') != 'C' and result.stderr and 'fetch' in args:
            result.stderr = result.stderr.replace("couldn't find remote ref", 'impossible de trouver la reference distante')
        return result
    subprocess.run = french_run
    try:
        assert 'stale' in refused(rb.cmd_branch, worktree, 'remote/only')
    finally:
        subprocess.run = real_run


def main():
    root = os.path.realpath(tempfile.mkdtemp(prefix='revit-bench-'))
    try:
        bench, worktree = make_repos(root)
        # samefile: Windows temp paths can come back as 8.3 short names (RUNNER~1) from one side only.
        assert os.path.samefile(rb.bench_path(worktree), bench)

        # An unpushed worktree commit goes on the bench, detached, and Reload is enough.
        out = quiet(rb.cmd_branch, worktree, 'feature/x')
        assert head(bench) == head(worktree), 'bench should run the worktree commit'
        assert rb.git(['branch', '--show-current'], bench) == '', 'bench should be detached'
        assert 'Reload' in out and 'CLOSE REVIT' not in out, out

        # Uncommitted worktree edits are reported, not silently ignored.
        with open(os.path.join(worktree, 'tool.py'), 'w') as handle:
            handle.write('v = 3\n')
        out = quiet(rb.cmd_branch, worktree, 'feature/x')
        assert 'NOT on the bench' in out, out
        run(['git', 'checkout', '--', 'tool.py'], worktree)

        # A lib/ change asks for a full Revit restart.
        lib_dir = os.path.join(worktree, 'Bainona-EG.extension', 'lib')
        if not os.path.isdir(lib_dir):
            os.makedirs(lib_dir)
        with open(os.path.join(lib_dir, 'shared.py'), 'w') as handle:
            handle.write('x = 1\n')
        run(['git', 'add', '-A'], worktree)
        run(['git', 'commit', '--quiet', '-m', 'lib'], worktree)
        out = quiet(rb.cmd_branch, worktree, 'feature/x')
        assert 'CLOSE REVIT' in out, out

        # Reverting that lib/ change still asks for a restart: Revit holds the lib it loaded last.
        run(['git', 'rm', '--quiet', os.path.join('Bainona-EG.extension', 'lib', 'shared.py')], worktree)
        run(['git', 'commit', '--quiet', '-m', 'revert lib'], worktree)
        out = quiet(rb.cmd_branch, worktree, 'feature/x')
        assert 'CLOSE REVIT' in out, out
        out = quiet(rb.cmd_branch, worktree, 'feature/x')  # same commit again: nothing new loaded
        assert 'CLOSE REVIT' not in out, out

        # A remote-only branch whose fetch fails is refused, never tested from the stale cache.
        run(['git', 'push', '--quiet', 'origin', 'feature/x:remote/only'], worktree)
        run(['git', 'fetch', '--quiet', '--no-write-fetch-head', 'origin'], bench)  # cached, no record of when
        good_url = rb.git(['remote', 'get-url', 'origin'], bench)
        run(['git', 'remote', 'set-url', 'origin', os.path.join(root, 'missing.git')], bench)
        try:
            quiet(rb.cmd_branch, worktree, 'remote/only')
        except rb.BenchError as ex:
            assert 'stale' in str(ex), ex
        else:
            raise AssertionError('a failed fetch must not fall back to the cached origin ref')
        run(['git', 'remote', 'set-url', 'origin', good_url], bench)

        check_offline(root, bench, worktree, good_url)

        # Tracked edits on the bench block any switch.
        with open(os.path.join(bench, 'tool.py'), 'w') as handle:
            handle.write('local edit\n')
        for call in ((rb.cmd_branch, worktree, 'feature/x'), (rb.cmd_main, worktree)):
            try:
                quiet(*call)
            except rb.BenchError:
                pass
            else:
                raise AssertionError('a dirty bench must refuse {0}'.format(call[0].__name__))
        run(['git', 'checkout', '--', 'tool.py'], bench)

        # Unknown branch is an error, and main puts the bench back.
        try:
            quiet(rb.cmd_branch, worktree, 'no/such-branch')
        except rb.BenchError:
            pass
        else:
            raise AssertionError('unknown branch must fail')
        quiet(rb.cmd_main, worktree)
        assert rb.git(['branch', '--show-current'], bench) == 'main'
        assert head(bench) == rb.git(['rev-parse', 'origin/main'], bench)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print('test_revit_bench: all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
