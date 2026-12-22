"""Key-pair recovery and the Windows ACL command boundary, with no GitHub access."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import github_beta


class KeySecurityTests(unittest.TestCase):
    def test_local_public_part_recovers_without_replacing_private_key(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, public = github_beta.prepare_read_key(
                Path(temporary), "SyntheticOwner/SyntheticRepo"
            )
            key = Path(source["identity_file"])
            original = key.read_bytes()
            public_path = key.with_suffix(".pub")
            public_path.unlink()
            recovered, recovered_public = github_beta.prepare_read_key(
                Path(temporary), "SyntheticOwner/SyntheticRepo"
            )
            self.assertEqual(source, recovered)
            self.assertEqual(public.split()[:2], recovered_public.split()[:2])
            self.assertEqual(key.read_bytes(), original)
            public_path.write_text("ssh-ed25519 invalid-public-key")
            with self.assertRaisesRegex(ValueError, "passt nicht"):
                github_beta.prepare_read_key(
                    Path(temporary), "SyntheticOwner/SyntheticRepo"
                )
            self.assertEqual(key.read_bytes(), original)

    def test_windows_acl_path_is_passed_as_data(self):
        path = Path("/synthetic/windows folder/key with quote'")
        with (
            patch.object(github_beta.subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch.object(
                github_beta.subprocess,
                "check_output",
                return_value=b'"tester","S-1-5-21-123-456-789-1001"',
            ),
            patch.object(github_beta.subprocess, "run") as command,
        ):
            github_beta._restrict_windows_acl(path)
            args = command.call_args_list[0].args[0]
            self.assertIn(str(path), args)
            self.assertIn("/inheritancelevel:r", args)
            verify = command.call_args_list[1]
            self.assertNotIn(str(path), verify.args[0][-1])
            self.assertEqual(verify.kwargs["env"]["FREESHOW_SYNC_ACL_PATH"], str(path))
