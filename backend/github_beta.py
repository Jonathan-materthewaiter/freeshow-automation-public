"""Dedicated GitHub Beta export transport; credentials remain on their respective machines."""
import os
import re
import shlex
import shutil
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


def _restrict_windows_acl(path, directory=False):
    system = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32'
    if path.is_symlink() or getattr(path.stat(), 'st_file_attributes', 0) & 1024 or (not directory and path.stat().st_nlink != 1):
        raise ValueError('Verknüpfung im Schlüsselpfad. Einrichtung abgebrochen.')
    script = r"""
$ErrorActionPreference = 'Stop'
$path = $env:FREESHOW_SYNC_ACL_PATH
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$item = Get-Item -LiteralPath $path -Force
if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 16 }
$acl = Get-Acl -LiteralPath $path
if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) {
    try {
        $acl.SetOwner($sid)
        Set-Acl -LiteralPath $path -AclObject $acl
    } catch { exit 11 }
}
try {
    $acl = Get-Acl -LiteralPath $path
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($rule in @($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))) {
        $acl.RemoveAccessRuleSpecific($rule)
    }
    $inherit = if ($item.PSIsContainer) { 'ContainerInherit, ObjectInherit' } else { 'None' }
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl',$inherit,'None','Allow'))
    Set-Acl -LiteralPath $path -AclObject $acl
} catch { exit 12 }
$acl = Get-Acl -LiteralPath $path
if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { exit 11 }
if (!$acl.AreAccessRulesProtected) { exit 14 }
$rules = @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))
foreach ($rule in $rules) {
    if ($rule.IsInherited -or $rule.IdentityReference.Value -ne $sid.Value -or $rule.AccessControlType -ne 'Allow') { exit 13 }
}
if ($rules.Count -ne 1 -or $rules[0].FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl) { exit 15 }
exit 0
"""
    try:
        subprocess.run([str(system / 'WindowsPowerShell/v1.0/powershell.exe'), '-NoProfile', '-NonInteractive', '-Command', script],
                       env={**os.environ, 'FREESHOW_SYNC_ACL_PATH': str(path)}, check=True, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=15)
    except subprocess.CalledProcessError as exc:
        reason = {11: 'Eigentümer prüfen. Bitte das ursprüngliche Windows-Konto verwenden.',
                  12: 'Windows verweigert das Setzen privater Dateirechte.',
                  13: 'Fremde explizite Zugriffsrechte verblieben.',
                  14: 'Vererbte Dateirechte sind noch aktiv.',
                  15: 'Vollzugriff für das eigene Konto fehlt.',
                  16: 'Verknüpfung im Schlüsselpfad.'}.get(exc.returncode, f'PowerShell-Fehler {exc.returncode}.')
        raise ValueError('Schlüsselschutz: ' + reason) from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('PowerShell konnte die Schlüsselrechte nicht prüfen.') from exc


def prepare_read_key(directory, name, environment="beta"):
    comment = "FreeShow Sync " + environment.capitalize()
    folder = scoped_directory(directory, name)
    if os.name == 'nt':
        folder.mkdir(parents=True, exist_ok=True)
        _restrict_windows_acl(folder, directory=True)
    hosts = pin_host(folder)
    private, public = folder / 'read_ed25519', folder / 'read_ed25519.pub'
    if not private.exists() and not public.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            key = Path(temp) / 'new_key'
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', comment, '-f', key.as_posix()],
                           check=True, capture_output=True, timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            # Never overwrite existing credentials, including another setup from the same laptop.
            os.link(key, private)
            os.link(key.with_suffix('.pub'), public)
    if not private.is_file():
        raise ValueError('Der private SSH-Schlüssel fehlt. Bitte die Einrichtung prüfen.')
    if os.name == 'nt':
        _restrict_windows_acl(private)
    elif private.stat().st_mode & 0o077:
        raise ValueError('Der private SSH-Schlüssel hat zu offene Dateirechte.')
    derived = subprocess.check_output(['ssh-keygen', '-y', '-f', private.as_posix()], stdin=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).decode('utf-8').strip().split()
    if len(derived) < 2 or derived[0] != 'ssh-ed25519':
        raise ValueError('Der lokale SSH-Schlüssel ist ungültig.')
    if not public.exists():
        atomic_write(public, (' '.join(derived[:2]) + ' ' + comment + '\n').encode())
    if public.read_text().split()[:2] != derived[:2]:
        raise ValueError('Der öffentliche Schlüssel passt nicht zum privaten SSH-Schlüssel.')
    return {'git_url': repo_url(name), 'identity_file': str(private), 'known_hosts_file': str(hosts),
            'ref': 'refs/heads/main', 'manifest_directory': '.'}, public.read_text().strip()


def git_environment(identity, hosts):
    identity = Path(identity).expanduser().resolve(strict=True)
    hosts = Path(hosts).expanduser().resolve(strict=True)
    if hosts.read_bytes() != GITHUB_HOST_KEY:
        raise ValueError('GitHub-Hostschlüssel konnte nicht verifiziert werden.')
    empty = '/dev/null'
    executable = 'ssh'
    if os.name == 'nt':
        blank = hosts.parent / 'empty_ssh_config'
        if not blank.exists():
            atomic_write(blank, b'')
        if blank.read_bytes():
            raise ValueError('Die private SSH-Konfiguration ist nicht leer.')
        empty = blank.as_posix()
        ssh_path = shutil.which('ssh.exe')
        if not ssh_path:
            raise ValueError('Windows-SSH wurde nicht gefunden.')
        executable = Path(ssh_path).as_posix()
    ssh = [executable, '-F', empty, '-i', identity.as_posix(), '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
           '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', f'UserKnownHostsFile={hosts.as_posix()}',
           '-o', f'GlobalKnownHostsFile={empty}', '-o', 'HostKeyAlgorithms=ssh-ed25519', '-o', 'ConnectTimeout=10']
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_SSH_COMMAND=shlex.join(ssh), GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=empty)
    return env
