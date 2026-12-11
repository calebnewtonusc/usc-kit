"""The other tools, with made-up people and no network."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = """
code: "BISC 101"
absences: { allowed: 2, used: 1 }
grading:
  - { name: "Midterm", weight: 50, score: 80 }
  - { name: "Final", weight: 50 }
deliverables:
  - { name: "Midterm", due: 2027-02-24, type: exam, status: todo, source: "p7" }
policies:
  late: "No late work, period."
"""


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "coursework/courses").mkdir(parents=True)
        (self.home / "coursework/semester.yml").write_text('term: "Spring 2027"\nends: 2027-05-12\n')
        (self.home / "coursework/courses/bisc.yml").write_text(LEDGER)
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "PYTHONDONTWRITEBYTECODE": "1",
                    "COURSEWORK_DIR": str(self.home / "coursework"), "SCHOOL_MEMORY": str(self.home / "memory"),
                    "COURSEWORK_TODAY": "2027-02-22", "APPDATA": str(self.home / "AppData")}

    def run_tool(self, script, *args, stdin=None):
        return subprocess.run([sys.executable, str(ROOT / script), *args], env=self.env, input=stdin,
                              capture_output=True, text=True, encoding="utf-8")

    def test_semester_answers_come_from_the_file(self):
        self.assertIn("1 left of 2", self.run_tool("coursework.py", "attendance", "bisc").stdout)
        self.assertIn("average 100.0%", self.run_tool("coursework.py", "grade", "bisc", "--target", "90").stdout)
        self.assertIn("No late work", self.run_tool("coursework.py", "policy", "bisc", "late").stdout)

    def test_memory(self):
        self.assertEqual(self.run_tool("memory.py", "--quiet").stdout, "")
        self.run_tool("memory.py", "save", "me", "Learns", "best", "from", "quizzes")
        out = self.run_tool("memory.py", "--quiet").stdout
        self.assertIn("Learns best from quizzes", out)
        self.assertIn("Midterm", out)  # two days away in the semester file
        self.assertIn("already", self.run_tool("memory.py", "save", "me", "Learns best from quizzes").stdout)
        self.assertIn("quizzes", self.run_tool("memory.py", "search", "learns").stdout)
        for bad in (("../evil", "x"), ("me", "my password is hunter2")):
            self.assertNotEqual(self.run_tool("memory.py", "save", *bad).returncode, 0)
        self.assertFalse((self.home / "evil.md").exists())

    def ask(self, *messages):
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **m}) + "\n" for i, m in enumerate(messages))
        return [json.loads(x)["result"] for x in self.run_tool("school_mcp.py", stdin=lines).stdout.splitlines()]

    def test_mcp(self):
        def use(name, **given):
            return {"method": "tools/call", "params": {"name": name, "arguments": given}}
        start, listed, saved, due, missing, dash = self.ask(
            {"method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "tools/list"},
            use("memory_save", file="now", text="Studying for the midterm"), use("semester_due", days=5),
            use("brightspace_feedback", course="BISC"), use("semester_policy", course="--json"))
        self.assertEqual(start["protocolVersion"], "2025-06-18")
        tools = {t["name"]: t for t in listed["tools"]}
        self.assertTrue(tools["brightspace_due"]["annotations"]["readOnlyHint"])
        self.assertTrue(tools["brightspace_submit"]["annotations"]["destructiveHint"])
        self.assertIn("saved", saved["content"][0]["text"])
        self.assertIn("Midterm", due["content"][0]["text"])
        self.assertTrue(missing["isError"] and "item" in missing["content"][0]["text"])
        self.assertTrue(dash["isError"])

    def test_every_mcp_tool_matches_its_command(self):
        sys.path.insert(0, str(ROOT))
        import school_mcp
        for name, (script, verb, _, positional, options) in school_mcp.TOOLS.items():
            if not verb or script == "coursework.py":
                continue
            help_text = self.run_tool(script, verb, "--help").stdout
            self.assertIn("usage", help_text, name)
            for option in options:
                flag = {"body*": "--body-file"}.get(option, "--" + option.rstrip("*").replace("_", "-"))
                self.assertIn(flag, help_text, name)

    def test_connect_keeps_other_settings(self):
        file = self.home / ".cursor/mcp.json"
        file.parent.mkdir()
        file.write_text('{"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}')
        self.assertEqual(self.run_tool("connect.py", "cursor").returncode, 0)
        got = json.loads(file.read_text())
        self.assertEqual((got["theme"], set(got["mcpServers"])), ("dark", {"other", "school"}))
        self.run_tool("connect.py", "--remove", "cursor")
        self.assertEqual(set(json.loads(file.read_text())["mcpServers"]), {"other"})
        file.write_text("{ // a comment\n}")
        self.assertNotEqual(self.run_tool("connect.py", "cursor").returncode, 0)
        self.assertEqual(file.read_text(), "{ // a comment\n}")

    @unittest.skipUnless(sys.platform == "darwin", "iMessage is only on a Mac")
    def test_texts(self):
        folder = self.home / "Library/Messages"
        folder.mkdir(parents=True)
        db = sqlite3.connect(str(folder / "chat.db"), isolation_level=None)
        blob = b"streamtyped\x81NSString\x01\x94\x84\x01+\x10I'll do the deck"
        for statement in (
                "create table message (ROWID integer primary key, date, is_from_me, text, attributedBody, handle_id,"
                " associated_message_type)",
                "create table chat (ROWID integer primary key, display_name, chat_identifier)",
                "create table handle (ROWID integer primary key, id)",
                "create table chat_message_join (chat_id, message_id)", "create table chat_handle_join (chat_id, handle_id)",
                "create table attachment (ROWID integer primary key, transfer_name)",
                "create table message_attachment_join (message_id, attachment_id)",
                "insert into handle values (1, '+13105550100')", "insert into chat values (1, 'Group 3', 'chat1')",
                "insert into chat_handle_join values (1, 1)", "insert into chat_message_join values (1, 1), (1, 2)"):
            db.execute(statement)
        now = int((__import__("time").time() - 978307200 - 60) * 1e9)
        db.execute("insert into message values (1, ?, 0, null, ?, 1, 0)", (now, blob))
        db.execute("insert into message values (2, ?, 1, 'here https://example.com/deck', null, 0, 0)", (now + 10 ** 9,))
        db.close()
        self.assertIn("is off", self.run_tool("texts.py", "read", "group 3").stderr)
        # Turning it on takes a click, so the test makes the file the click would.
        (self.home / ".usc-kit").mkdir()
        (self.home / ".usc-kit/texts-on").write_text("")
        self.assertIn("+13105550100: I'll do the deck", self.run_tool("texts.py", "read", "group 3").stdout)
        self.assertIn("me: https://example.com/deck", self.run_tool("texts.py", "links", "group").stdout)
        self.assertIn("deck", self.run_tool("texts.py", "search", "DECK").stdout)


if __name__ == "__main__":
    unittest.main()
