"""Dedicated GitHub Beta export transport; credentials remain on their respective machines."""
import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path

from backend.export_history import atomic_write, digest

# Public host key published at https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints
GITHUB_HOST_KEY = b'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl\n'


def repo_name(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}', value) or value.endswith(('.git', '/.', '/..')):
        raise ValueError('Bitte den GitHub-Repositorynamen im Format Besitzer/Repository eingeben.')
    return value


def repo_url(name):
    return 'git@github.com:' + repo_name(name) + '.git'


def scoped_directory(base, name):
    return Path(base) / digest(repo_name(name).casefold().encode())[:24]


def pin_host(directory):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / 'github_known_hosts'
    if path.exists() and path.read_bytes() != GITHUB_HOST_KEY:
        raise ValueError('Der hinterlegte GitHub-Hostschlüssel stimmt nicht mit dem offiziellen Schlüssel überein.')
    if not path.exists():
        atomic_write(path, GITHUB_HOST_KEY)
    return path


def prepare_read_key(directory, name):
    folder = scoped_directory(directory, name)
    hosts = pin_host(folder)
    private, public = folder / 'read_ed25519', folder / 'read_ed25519.pub'
    if not private.exists() and not public.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            key = Path(temp) / 'new_key'
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'FreeShow Sync Beta', '-f', str(key)],
                           check=True, capture_output=True, timeout=15)
            # Never overwrite existing credentials, including another setup from the same laptop.
            os.link(key, private)
            os.link(key.with_suffix('.pub'), public)
    if not private.is_file() or not public.is_file():
        raise ValueError('Der lokale Schlüsselsatz ist unvollständig. Bitte die Einrichtung prüfen.')
    if private.stat().st_mode & 0o077:
        raise ValueError('Der private Beta-Schlüssel hat zu offene Dateirechte.')
    return {'git_url': repo_url(name), 'identity_file': str(private), 'known_hosts_file': str(hosts),
            'ref': 'refs/heads/main', 'manifest_directory': '.'}, public.read_text().strip()


def git_environment(identity, hosts):
    identity = Path(identity).expanduser().resolve(strict=True)
    hosts = Path(hosts).expanduser().resolve(strict=True)
    if hosts.read_bytes() != GITHUB_HOST_KEY:
        raise ValueError('GitHub-Hostschlüssel konnte nicht verifiziert werden.')
    ssh = ['ssh', '-F', '/dev/null', '-i', str(identity), '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
           '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', f'UserKnownHostsFile={hosts}',
           '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=10']
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_SSH_COMMAND=shlex.join(ssh), GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null')
    return env
