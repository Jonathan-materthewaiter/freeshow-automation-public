"""Targeted regression for the real FreeShow 1.6.8 cleared-output response."""

import unittest
from unittest.mock import Mock

from scripts.freeshow_sync import require_clear_outputs


class OutputGuardTests(unittest.TestCase):
    def test_only_cleared_values_are_safe(self):
        flags = dict.fromkeys(
            ("all", "background", "slide", "overlays", "audio", "slideTimers"), True
        )
        cleared = {
            "slide": None,
            "background": None,
            "transition": None,
            "overlays": [],
            "effects": [],
        }
        api = Mock(
            output_ids=[]
        )  # First output still has a dictionary after manual Clear.
        api.call.side_effect = (
            lambda action, **_: flags if action == "get_cleared" else cleared
        )
        require_clear_outputs(api)
        for field in ("slide", "audio", "slideTimers", "all"):
            with self.subTest(field=field):
                flags[field] = False
                with self.assertRaisesRegex(ValueError, "manuell beenden/leeren"):
                    require_clear_outputs(api)
                flags[field] = True
        # A nonempty output remains protected even if an inconsistent API reports cleared flags.
        cleared["slide"] = {"id": "synthetic-live"}
        with self.assertRaisesRegex(ValueError, "Ausgabe ist aktiv"):
            require_clear_outputs(api)
        cleared["slide"] = None
        cleared["unknown"] = "unknown-content"
        with self.assertRaises(ValueError):
            require_clear_outputs(api)
        del cleared["unknown"]
        flags.pop("audio")
        with self.assertRaisesRegex(ValueError, "nicht eindeutig prüfbar"):
            require_clear_outputs(api)
