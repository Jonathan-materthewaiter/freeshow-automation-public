"""Exercise the Windows Tk UI on a test display with platform operations mocked."""

import json
import tempfile
import time
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from windows import app


def until(root, predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.03)
    raise AssertionError("Tk UI did not reach expected state")


def main():
    with tempfile.TemporaryDirectory(prefix="freeshow-win-ui-") as temporary:
        data = Path(temporary)
        repository = "SyntheticOwner/SyntheticBeta"
        cache = app.scoped_directory(data / "cache" / "github-beta", repository)
        cache.mkdir(parents=True)
        today = date.today()
        events = [
            {
                "id": ident,
                "date": (today + timedelta(days=offset)).isoformat(),
                "time": at,
                "location": location,
                "latest": 1,
            }
            for ident, offset, at, location in [
                ("old", -8, "12:00", "Testort A"),
                ("yesterday", -1, "15:00", "Testort B"),
                ("today-early", 0, "08:00", "Testort A"),
                ("today-late", 0, "16:00", "Testort B"),
                ("later", 3, "10:00", "Testort A"),
            ]
        ]
        manifest = cache / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "environment": "beta",
                    "available_locations": ["Testort A", "Testort B"],
                    "events": {event["id"]: event for event in events},
                }
            )
        )
        before = manifest.read_bytes()
        (data / "settings.json").write_text(
            json.dumps(
                {
                    "repository": repository,
                    "locations": ["Testort A", "Testort B"],
                    "start_freeshow": False,
                }
            )
        )
        fake_executable = data / "FreeShow.exe"
        fake_executable.touch()
        process = {"running": False}

        def launch(path):
            assert path == fake_executable
            process["running"] = True

        fake_sync = Mock(return_value=("synthetic-project", False))
        root = tk.Tk()
        with (
            patch.object(app, "DATA", data),
            patch.object(
                app.platform, "running", side_effect=lambda: process["running"]
            ),
            patch.object(app.platform, "api_reachable", return_value=False),
            patch.object(
                app.platform,
                "lan_addresses",
                return_value=[("Ethernet", "192.0.2.10"), ("Wi-Fi", "192.0.2.11")],
            ),
            patch.object(app.platform, "find_executable", return_value=fake_executable),
            patch.object(app.platform, "launch", side_effect=launch) as starter,
            patch.object(
                app, "cached_project", return_value={"project": {"id": "synthetic"}}
            ) as cached,
            patch.object(app, "FreeShow", return_value=Mock()),
            patch.object(app, "sync_project", fake_sync),
        ):
            window = app.SyncWindow(root)
            until(root, lambda: len(window.addresses) == 2 and not window.busy)
            assert window.sync_button.cget("style") == "Primary.TButton"
            assert window.open_button.cget("style") == "Primary.TButton"
            root.geometry("680x490")
            until(root, lambda: window.compact_layout is True)
            assert (
                window.scroll_canvas.bbox("all")[3]
                > window.scroll_canvas.winfo_height()
            )
            assert window.open_button.winfo_ismapped()
            assert (
                window.open_button.winfo_rooty() + window.open_button.winfo_height()
                <= root.winfo_rooty() + root.winfo_height()
            )
            root.geometry("1100x800")
            until(root, lambda: window.compact_layout is False)
            assert tuple(window.list.get_children()) == (
                "today-early",
                "today-late",
                "later",
            )
            assert fake_sync.call_count == 0
            window.archive.invoke()
            root.update()
            assert tuple(window.list.get_children()) == ("yesterday", "old")
            window.upcoming.invoke()
            root.update()
            assert tuple(window.list.get_children()) == (
                "today-early",
                "today-late",
                "later",
            )
            window.start_button.invoke()
            root.update()
            assert starter.call_count == 1
            window.start_freeshow()
            assert starter.call_count == 1
            assert (
                window.network_choice.current() == 0
                and not window.qr_link.get().startswith("http")
            )
            window.network_choice.current(2)
            window.remote_ready.set(True)
            window.update_qr()
            root.update()
            assert window.qr_link.get() == "http://192.0.2.11:5510"
            assert len(window.canvas.find_all()) > 100
            window.list.selection_set("today-late")
            window.password.set("synthetic-password")
            window.open_project()
            until(root, lambda: not window.busy and fake_sync.call_count == 1)
            assert cached.call_args.args[1]["id"] == "today-late"
            assert fake_sync.call_args.args[2] == "beta"
            assert manifest.read_bytes() == before
            window.close()
        print(
            "Windows Tk UI logic passed under Linux with mocked platform calls: areas, archive, explicit project selection, start guard and QR."
        )


if __name__ == "__main__":
    main()
