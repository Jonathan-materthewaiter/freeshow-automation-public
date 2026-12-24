"""Publish explicitly approved Beta exports to an isolated, dedicated data repository."""
import fcntl
import os
import subprocess
import tempfile
from pathlib import Path

from backend.export_history import publish
from backend.github_beta import git_environment, pin_host, repo_name, repo_url


def configured(source='beta'):
    if source == 'production':
        return all(os.environ.get('FREESHOW_PRODUCTION_EXPORT_' + suffix) for suffix in ('REPOSITORY', 'KEY', 'STATE_DIR'))

    return all(os.environ.get(key) for key in ('FREESHOW_BETA_EXPORT_REPOSITORY', 'FREESHOW_BETA_EXPORT_KEY', 'FREESHOW_BETA_EXPORT_STATE_DIR'))


def publish_to_git(remote, state, event, project, env=None, source="beta"):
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
            revision, _ = publish(checkout, source, event, project, approved=True)
            git('add', '--', 'manifest.json', revision['file'])
            if git('diff', '--cached', '--name-only').stdout.strip():
                git('-c', 'user.name=FreeShow Sync', '-c', 'user.email=freeshow-sync@localhost', 'commit', '-m', 'Publish approved service')
                git('push', 'origin', 'HEAD:refs/heads/main')
            return revision


def publish_beta(event, project, excluded_repos, runtime_repo, source='beta'):
    if source not in ('production', 'beta'):
        raise ValueError('Ungültige Quelle.')
    prefix = 'FREESHOW_' + source.upper() + '_EXPORT_'
    other = 'FREESHOW_' + ('BETA' if source == 'production' else 'PRODUCTION') + '_EXPORT_'
    for suffix in ('REPOSITORY', 'KEY', 'STATE_DIR'):
        value = os.getenv(other + suffix)
        if value and (value.casefold() == os.environ[prefix + suffix].casefold() or
                      (suffix != 'REPOSITORY' and Path(value).resolve() == Path(os.environ[prefix + suffix]).resolve())):
            raise ValueError('Getrennte Freigabequellen erforderlich.')
    name = repo_name(os.environ[prefix + 'REPOSITORY'])
    if name.casefold() in {value.casefold() for value in excluded_repos}:
        raise ValueError('Das Sync-Export-Repository muss ein eigenes privates Daten-Repository sein.')
    state = Path(os.environ[prefix + 'STATE_DIR']).expanduser().resolve()
    runtime = Path(runtime_repo).resolve()
    if state.is_relative_to(runtime) or runtime.is_relative_to(state):
        raise ValueError('Die Veröffentlichungsdaten müssen außerhalb des Planer-Checkouts liegen.')
    hosts = pin_host(state)
    env = git_environment(os.environ[prefix + 'KEY'], hosts)
    return publish_to_git(repo_url(name), state, event, project, env, source)
