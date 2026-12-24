"""Reproducibly assemble the x64 Windows portable ZIP on a Linux build host."""

import argparse
import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.4"
ASSETS = {
    "python-stripped.tar.gz": (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.13.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932",
    ),
    "mingit.zip": (
        "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip",
        "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
    ),
    "portablegit.7z.exe": (
        "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/PortableGit-2.56.1.2-64-bit.7z.exe",
        "61c3b2828a05e801c8b0f70abfd6df3d8af8c25dfd117d96aadb28f6f326f391",
    ),
    "zig.tar.xz": (
        "https://ziglang.org/download/0.15.2/zig-x86_64-linux-0.15.2.tar.xz",
        "02aa270f183da276e5b5920b1dac44a63f1a49e55050ebde3aecc9eb82f93239",
    ),
    "qrcode.whl": (
        "https://files.pythonhosted.org/packages/dd/b8/d2d6d731733f51684bbf76bf34dab3b70a9148e8f2cef2bb544fccec681a/qrcode-8.2-py3-none-any.whl",
        "16e64e0716c14960108e85d853062c9e8bba5ca8252c0b4d0231b9df4060ff4f",
    ),
    "colorama.whl": (
        "https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl",
        "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6",
    ),
}


def verified_asset(directory, name):
    url, expected = ASSETS[name]
    path = directory / name
    if not path.exists():
        with (
            urllib.request.urlopen(url, timeout=120) as source,
            tempfile.NamedTemporaryFile(dir=directory, delete=False) as target,
        ):
            shutil.copyfileobj(source, target)
            temporary = Path(target.name)
        temporary.replace(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Prüfsumme stimmt nicht: {name}")
    return path


def build(downloads, output, sevenzip):
    downloads.mkdir(parents=True, exist_ok=True)
    assets = {name: verified_asset(downloads, name) for name in ASSETS}
    zig = downloads / "zig-x86_64-linux-0.15.2" / "zig"
    if not zig.is_file():
        with tarfile.open(assets["zig.tar.xz"]) as archive:
            archive.extractall(downloads, filter="data")
    env = {
        **os.environ,
        "ZIG_GLOBAL_CACHE_DIR": str(downloads / "zig-cache"),
        "ZIG_LOCAL_CACHE_DIR": str(downloads / "zig-local"),
        "SOURCE_DATE_EPOCH": "1797811200",
    }
    with tempfile.TemporaryDirectory(
        prefix="freeshow-win-build-", dir=downloads
    ) as temporary:
        work = Path(temporary)
        stage = work / "FreeShow-Sync-Windows-x64"
        stage.mkdir()
        with tarfile.open(assets["python-stripped.tar.gz"]) as archive:
            archive.extractall(stage, filter="data")
        # The application has a fixed bundled environment. Its interpreter, standard
        # runtime, Tk, DLLs and licenses are retained; package-installation tooling is unnecessary.
        python_lib = stage / "python" / "Lib"
        unused = [
            python_lib / "ensurepip",
            python_lib / "venv",
            python_lib / "site-packages" / "pip",
        ]
        unused.extend((python_lib / "site-packages").glob("pip-*.dist-info"))
        for directory in unused:
            if directory.is_dir():
                shutil.rmtree(directory)
        with zipfile.ZipFile(assets["mingit.zip"]) as archive:
            archive.extractall(stage / "git")
        keygen = work / "keygen"
        subprocess.run(
            [
                sevenzip,
                "x",
                "-y",
                f"-o{keygen}",
                str(assets["portablegit.7z.exe"]),
                "usr/bin/ssh-keygen.exe",
            ],
            check=True,
            capture_output=True,
        )
        shutil.copy2(
            keygen / "usr/bin/ssh-keygen.exe", stage / "git/usr/bin/ssh-keygen.exe"
        )
        for name in ("qrcode.whl", "colorama.whl"):
            with zipfile.ZipFile(assets[name]) as archive:
                archive.extractall(stage / "python/Lib/site-packages")
        for relative in (
            "windows/app.py",
            "windows/platform_support.py",
            "desktop/event_list.py",
            "desktop/sources.py",
            "backend/export_history.py",
            "backend/github_beta.py",
            "scripts/freeshow_sync.py",
        ):
            destination = stage / "app" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, destination)
        resource = work / "launcher.res"
        subprocess.run(
            [str(zig), "rc", "-fo", str(resource), "launcher.rc"],
            cwd=ROOT / "windows",
            env=env,
            check=True,
        )
        subprocess.run(
            [
                str(zig),
                "cc",
                "-target",
                "x86_64-windows-gnu",
                "-O2",
                "-s",
                "-municode",
                "-Wl,--subsystem,windows",
                "launcher.c",
                str(resource),
                "-o",
                str(stage / "FreeShow-Sync.exe"),
            ],
            cwd=ROOT / "windows",
            env=env,
            check=True,
        )
        shutil.copy2(ROOT / "windows/README.md", stage / "README.md")
        for required in (
            "FreeShow-Sync.exe",
            "python/pythonw.exe",
            "python/DLLs/_tkinter.pyd",
            "python/tcl/tcl8.6/init.tcl",
            "git/cmd/git.exe",
            "git/usr/bin/ssh.exe",
            "git/usr/bin/ssh-keygen.exe",
            "git/usr/bin/msys-crypto-4.dll",
            "git/usr/bin/msys-2.0.dll",
        ):
            if not (stage / required).is_file():
                raise ValueError(f"Fehlende Windows-Paketdatei: {required}")
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(
            output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    # Do not include an installation's state or build-host timestamps.
                    info = zipfile.ZipInfo(
                        path.relative_to(work).as_posix(), (2026, 12, 21, 0, 0, 0)
                    )
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with (
                        path.open("rb") as source,
                        archive.open(info, "w") as destination,
                    ):
                        shutil.copyfileobj(source, destination)
        print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "dist" / f"FreeShow-Sync-Windows-x64-{VERSION}.zip",
    )
    parser.add_argument("--sevenzip", default=shutil.which("7z") or "7z")
    args = parser.parse_args()
    build(args.downloads.resolve(), args.output.resolve(), args.sevenzip)
