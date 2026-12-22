"""Publish explicitly approved Beta exports to an isolated, dedicated data repository."""
import fcntl
import json
import os
import subprocess
import tempfile
from pathlib import Path

from backend.export_history import publish
from backend.github_beta import git_environment, pin_host, repo_name, repo_url


def configured():
    return all(os.environ.get(key) for key in ('FREESHOW_BETA_EXPORT_REPOSITORY', 'FREESHOW_BETA_EXPORT_KEY', 'FREESHOW_BETA_EXPORT_STATE_DIR'))


def publish_to_git(remote, state, event, project, env=None):
    """Use a fresh isolated clone; the only remote mutation is a normal fast-forward push."""
    state = Path(state)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / '.publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix='publish-', dir=state) as work:
            checkout = Path(work) / 'repository'
            def git(*args):
                return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], cwd=checkout if checkout.exists() else work,
                                      env=env, check=True, capture_output=True, timeout=60)
            git('clone', '--depth=1', '--single-branch', '--branch', 'main', '--no-recurse-submodules', remote, str(checkout))
            tracked = git('ls-files', '-z').stdout.decode().split('\0')
            # A dedicated source has no songs, calendar, PDFs, or unrelated data.
            if any(path and path not in ('README.md', 'manifest.json') and not (path.startswith('versions/') and path.endswith('.project')) for path in tracked):
                raise ValueError('Das Export-Repository enthält fremde Dateien. Veröffentlichung abgebrochen.')
            if any(path.is_symlink() for path in checkout.rglob('*') if '.git' not in path.relative_to(checkout).parts):
                raise ValueError('Symlinks im Export-Repository sind unzulässig.')
            revision, _ = publish(checkout, 'beta', event, project, approved=True)
            git('add', '--', 'manifest.json', revision['file'])
            if git('diff', '--cached', '--name-only').stdout.strip():
                git('-c', 'user.name=FreeShow Beta', '-c', 'user.email=freeshow-beta@localhost', 'commit', '-m', 'Publish approved Beta service')
                git('push', 'origin', 'HEAD:refs/heads/main')
            return revision


def publish_beta(event, project, excluded_repos, runtime_repo):
    name = repo_name(os.environ['FREESHOW_BETA_EXPORT_REPOSITORY'])
    if name.casefold() in {value.casefold() for value in excluded_repos}:
        raise ValueError('Das Beta-Export-Repository muss ein eigenes privates Daten-Repository sein.')
    state = Path(os.environ['FREESHOW_BETA_EXPORT_STATE_DIR']).expanduser().resolve()
    runtime = Path(runtime_repo).resolve()
    if state.is_relative_to(runtime) or runtime.is_relative_to(state):
        raise ValueError('Die Veröffentlichungsdaten müssen außerhalb des Planer-Checkouts liegen.')
    hosts = pin_host(state)
    env = git_environment(os.environ['FREESHOW_BETA_EXPORT_KEY'], hosts)
    return publish_to_git(repo_url(name), state, event, project, env)
