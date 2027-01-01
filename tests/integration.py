"""Exercise real scripts with a temporary HOME and an offline SSH stand-in."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=REPO / "tests", prefix="fake home ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / ".local/bin"
        self.queue = self.bin / "mac-queue"
        self.client = self.bin / "mac-queue-ssh"
        self.env = dict(HOME=str(self.home), PATH="/usr/bin:/bin:/usr/sbin:/sbin")

    def invoke(self, *args, expected=0, **env):
        result = subprocess.run(
            args, env=dict(self.env, **env), text=True, capture_output=True, timeout=10
        )
        self.assertEqual(result.returncode, expected, (result.stdout, result.stderr))
        return result.stdout

    def install(self, *args, **kw):
        self.invoke(REPO / "install.sh", *args, **kw)

    def test_append_once(self):
        for role in ("client", "host"):
            for agent, path in (
                ("codex", ".codex/AGENTS.md"),
                ("claude", ".claude/CLAUDE.md"),
            ):
                policy = self.home / path
                policy.parent.mkdir(exist_ok=True)
                policy.write_text("Keep my existing instructions")
                self.install(role, agent)
                once = policy.read_text()
                self.assertTrue(once.startswith("Keep my existing instructions\n"))
                self.assertIn(
                    (REPO / f"instructions/{agent}-{role}.md").read_text(), once
                )
                self.install(role, agent)
                self.assertEqual(once, policy.read_text())

    def test_refuse_replacement(self):
        self.bin.mkdir(parents=True)
        self.queue.write_text("old")
        self.install("host", "codex", expected=1)
        self.assertEqual(self.queue.read_text(), "old")
        self.assertFalse((self.home / ".codex").exists())
        policy = self.home / ".claude/CLAUDE.md"
        policy.parent.mkdir()
        policy.write_text("Use mac-queue already")
        self.install("client", "claude", expected=1)
        self.assertEqual(policy.read_text(), "Use mac-queue already")
        self.assertFalse(self.client.exists())

    def test_ssh(self):
        self.install("host")
        self.install("client")
        self.assertFalse((self.home / ".codex").exists())
        # PATH contains only our fixture. No network access, even on a typo.
        ssh = self.bin / "ssh"
        ssh.write_text("""#!/bin/sh
set -eu
[ "$1 $2 $3 $4" = "-o BatchMode=yes -- test-mac" ] && [ "$#" = 5 ] || exit 99
exec /usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin SSH_CONNECTION=fixture /bin/sh -c "$5"
""")
        ssh.chmod(0o700)
        self.env.update(PATH=str(self.bin), MAC_QUEUE_HOST="test-mac")
        self.assertIn("empty", self.invoke(self.client, "status"))
        args = (
            "hold",
            "quiet",
            "--id",
            "myplan",
            "--gb",
            "10",
            "--minutes",
            "2",
            "--name",
            "Case 'one'",
            "--plan",
            'a "quote"; $(echo injected) $HOME',
        )
        self.invoke(self.client, *args, expected=1)
        self.invoke(
            self.client, "priority", "--label", "batch", "--low", CODEX_THREAD_ID="beta"
        )
        self.invoke(
            self.client,
            "priority",
            "--owner",
            "ssh:alpha",
            "--high",
            CODEX_THREAD_ID="alpha",
        )
        self.assertIn("owner:ssh:alpha high", self.invoke(self.client, "priority"))
        self.invoke(self.client, *args, "--label", "batch", CODEX_THREAD_ID="alpha")
        status = self.invoke(self.client, "status")
        self.assertIn("Case 'one' [ssh:alpha]", status)
        self.assertIn(args[-1], status)
        self.assertIn("[low] label=batch", status)
        edit = (
            "update",
            "myplan",
            "--note",
            "don't expand $HOME",
            "--priority",
            "medium",
        )
        self.invoke(self.client, *edit, CODEX_THREAD_ID="beta", expected=2)
        self.assertIn("rev 1", self.invoke(self.client, "status"))
        self.invoke(self.client, *edit, CODEX_THREAD_ID="alpha")
        status = self.invoke(self.client, "status")
        self.assertIn("rev 2 updated", status)
        self.assertIn("[medium] label=batch", status)
        self.assertIn("don't expand $HOME", status)
        self.invoke(
            self.queue, "approve", "myplan", "--revision", "2", CODEX_THREAD_ID="coordinator"
        )
        self.assertIn("approved by coordinator", self.invoke(self.client, "status"))
        token = self.invoke(self.client, "approval", "myplan", CODEX_THREAD_ID="alpha")
        self.assertEqual(token, self.invoke(self.queue, "approval", "myplan"))
        self.invoke(self.client, "revoke", "myplan", CODEX_THREAD_ID="beta")
        self.invoke(self.queue, "approval", "myplan", expected=1)
        self.invoke(
            self.client,
            "move",
            "myplan",
            "--front",
            CODEX_THREAD_ID="alpha",
            expected=2,
        )
        self.invoke(self.client, "cancel", "myplan", CODEX_THREAD_ID="beta", expected=2)
        self.invoke(self.client, "cancel", "myplan", CODEX_THREAD_ID="alpha")
        self.invoke(self.client, *args, CODEX_THREAD_ID="alpha")
        self.assertIn("[high]", self.invoke(self.client, "status"))
        self.invoke(self.client, "cancel", "myplan", CODEX_THREAD_ID="alpha")
        self.invoke(self.client, *args, MAC_QUEUE_OWNER="claude-01")
        self.assertIn("[ssh:claude-01]", self.invoke(self.client, "status"))
        self.invoke(self.client, "cancel", "myplan", MAC_QUEUE_OWNER="claude-01")
        self.invoke(self.client, "status", MAC_QUEUE_HOST="-oBad", expected=1)
        self.invoke(self.client, "status", MAC_QUEUE_OWNER="a;bad", expected=1)

    def test_config_and_local_owner(self):
        self.install("host")
        self.assertEqual(
            json.loads(self.invoke(self.queue, "defaults")),
            json.loads(self.invoke(self.queue, "config")),
        )
        args = (
            "hold",
            "quiet",
            "--id",
            "plan",
            "--gb",
            "1",
            "--minutes",
            "1",
            "--name",
            "testing",
            "--plan",
            "demo",
        )
        self.invoke(self.queue, *args, SSH_CONNECTION="fixture", expected=125)
        self.assertIn("[terminal-", self.invoke(self.queue, *args))
        self.invoke(self.queue, "cancel", "plan")

    def test_priority_defaults_and_legacy(self):
        self.install("host")
        root = self.home / "Library/Application Support/Codex/mac-queue"
        root.mkdir(parents=True)
        (root / "last-owners.json").write_text('["first"]')
        self.assertIn("owner:first low", self.invoke(self.queue, "priority"))
        self.invoke(self.queue, "priority", "--label", "quick", "--high")
        self.assertIn("owner:first low", self.invoke(self.queue, "priority"))
        self.invoke(self.queue, "priority", "--owner", "first", "--normal")
        self.assertIn("owner:first medium", self.invoke(self.queue, "priority"))
        self.invoke(self.queue, "priority", "--owner", "first", "--clear")
        self.assertNotIn("owner:first", self.invoke(self.queue, "priority"))
        self.invoke(self.queue, "priority", "--label", "quick", expected=2)
        self.invoke(self.queue, "priority", "--low", expected=2)
        self.assertFalse((root / "queue.json").exists())

    def test_process_rules(self):
        q = runpy.run_path(str(REPO / "bin/mac-queue"))
        classify = q["classify"]
        self.assertEqual(classify("swiftc", 1), "build")
        self.assertEqual(classify("sample.xctest", 1), "test")
        self.assertIsNone(classify("python3", 100))
        self.assertEqual(classify("python3", 600 * 1024), "model")
        classify.__globals__["settings"] = dict(
            q["DEFAULTS"], model_names=["custom"], large_prefixes=[]
        )
        self.assertEqual(classify("custom", 1), "model")
        self.assertIsNone(classify("python3", 600 * 1024))
        self.assertIsNone(classify("vllm", 1))

    @unittest.skipUnless(sys.platform == "darwin", "macOS only")
    def test_system_probes(self):
        q = runpy.run_path(str(REPO / "bin/mac-queue"))
        self.assertIn(os.getpid(), q["processes"]())
        gb, pct = q["memory"]()
        self.assertGreaterEqual(gb, 0)
        self.assertTrue(0 <= pct <= 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
