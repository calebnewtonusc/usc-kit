"""No network and no Chrome: every course and person here is made up."""
import argparse
import contextlib
import datetime as dt
import hashlib
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent.parent / "brightspace.py"
loader = importlib.machinery.SourceFileLoader("brightspace", str(SCRIPT))
bs = importlib.util.module_from_spec(importlib.util.spec_from_loader("brightspace", loader))
loader.exec_module(bs)

NOW = dt.datetime.now(dt.timezone.utc)
ENROLL = "/lp/enrollments/myenrollments/?orgUnitTypeId=3&pageSize=100"


def iso(days):
    return (NOW + dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def unit(i, name, **access):
    return {"OrgUnit": {"Id": i, "Name": name, "Code": ""},
            "Access": {"IsActive": True, "CanAccess": True, **access}}


class Fake:
    """Answers from a dict. A path that isn't in it is one the course hides."""

    def __init__(self, pages):
        self.pages = pages

    def get(self, path):
        if path not in self.pages:
            raise bs.Forbidden(path)
        return self.pages[path]


def run(fn, client, **args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        fn(client, argparse.Namespace(**args))
    return out.getvalue(), err.getvalue()


class Courses(unittest.TestCase):
    def test_codes_from_different_schools(self):
        for name, want in {"20263_13102 BISC-101: Cells": "BISC 101",
                           "Fall 2026 MA 26100-001 LEC": "MA 26100",
                           "PSYC1000 Intro": "PSYC 1000",
                           "Library orientation": "Library orientation"}.items():
            self.assertEqual(bs.course_code({"Name": name}), want)

    def test_old_terms_and_ended_courses_drop(self):
        items = [unit(1, "20253_1 ART-10: Old"), unit(2, "20263_1 BISC-101: A"), unit(3, "Advising hub"),
                 unit(4, "20263_2 MATH-125: B", EndDate=iso(-3)), unit(5, "20263_3 ART-20: C", IsActive=False)]
        self.assertEqual([i["OrgUnit"]["Id"] for i in bs.current_only(items, NOW)], [2, 3])

    def test_lecture_and_lab_share_a_name_but_two_courses_stop(self):
        c = Fake({ENROLL: {"Items": [unit(1, "BISC-101: Lecture"), unit(2, "BISC-101: Lab"),
                                     unit(3, "ART-100: A"), unit(4, "ART-200: B")]}})
        self.assertEqual([x["id"] for x in bs.find_courses(c, "bisc 101")], [1, 2])
        with self.assertRaisesRegex(SystemExit, "ART 100, ART 200"):
            bs.find_courses(c, "art")

    def test_an_item_is_never_guessed(self):
        rows = [{"id": 1, "name": "Essay 2"}, {"id": 2, "name": "Essay 2 rough draft"}]
        self.assertEqual(bs.pick("essay 2", rows, "assignment")["id"], 1)
        self.assertEqual(bs.pick("rough", rows, "assignment")["id"], 2)
        with self.assertRaisesRegex(SystemExit, "matches 2"):
            bs.pick("essay", rows, "assignment")
        with self.assertRaisesRegex(SystemExit, "matches no"):
            bs.pick("lab", rows, "assignment")


class Due(unittest.TestCase):
    def test_statuses(self):
        box = "/le/7/dropbox/folders/"
        folders = [{"Id": 1, "Name": "Essay", "DueDate": iso(2)},
                   {"Id": 2, "Name": "Late lab", "DueDate": iso(-2)},
                   {"Id": 3, "Name": "Old and done", "DueDate": iso(-2)},
                   {"Id": 4, "Name": "Locked", "DueDate": iso(1)},
                   {"Id": 5, "Name": "Poster", "DueDate": iso(1), "SubmissionType": 2},
                   {"Id": 6, "Name": "Next year", "DueDate": iso(300)}]
        c = Fake({ENROLL: {"Items": [unit(7, "BISC-101: A")]}, box: folders,
                  f"{box}1/submissions/": [{"Submissions": [{"Id": 9}]}],
                  f"{box}2/submissions/": [],
                  f"{box}3/submissions/": [{"Submissions": [{"Id": 8}]}]})
        out, err = run(bs.cmd_due, c, days=14, json=True)
        self.assertEqual({r["name"]: r["status"] for r in json.loads(out)},
                         {"Essay": "submitted", "Late lab": "not submitted",
                          "Locked": "unknown", "Poster": "in person"})
        self.assertIn("BISC 101 quizzes", err)  # hidden gets said, never read as "none"


class Hostile(unittest.TestCase):
    def test_escape_codes_never_reach_the_terminal(self):
        bad = "\x1b[2J\x1b]0;pwned\x07"
        html = "<p>Room 5&#27;[2J <a href='https://x.test/&#27;a'>map</a>"
        c = Fake({ENROLL: {"Items": [unit(7, "BISC-101: A")]},
                  "/le/7/news/": [{"Title": bad + "Moved", "StartDate": iso(-1),
                                   "Body": {"Text": "", "Html": html}}]})
        out, _ = run(bs.cmd_news, c, days=7, json=False)
        self.assertNotIn("\x1b", out)
        self.assertIn("Moved", out)
        self.assertIn("map: https://x.test/", out)

    def test_names_cannot_leave_the_download_folder(self):
        for name in ("../../x", "..", "/etc/passwd", ".zshrc", "", "C:\\x", "con.txt", "a. ", "x" * 500 + ".pdf"):
            safe = bs.safe_name(name)
            self.assertEqual(Path("/a/b", safe).resolve().parent, Path("/a/b").resolve())
            self.assertFalse(safe.startswith(".") or safe.endswith((".", " ")) or len(safe) > 112)
        self.assertEqual(bs.safe_name("con.txt"), "_con.txt")
        self.assertEqual(bs.safe_name("x" * 500 + ".pdf")[-4:], ".pdf")

    def test_paths_stay_on_the_brightspace_api(self):
        v = bs.KNOWN_GOOD
        self.assertEqual(bs.api_path("/le/7/news/", v), "/d2l/api/le/1.75/7/news/")
        self.assertEqual(bs.api_path("/d2l/api/le/1.99/7/news/", v), "/d2l/api/le/1.99/7/news/")
        for path in ("https://evil.test/", "/le/../../logout", "/d2l/logout",
                     "/le//evil.test", "/le/7@evil", "/le/a b", "/le/%2e%2e/%2e%2e/logout",
                     "/le/7/..%2f..%2flogout", "/le/7;x/news/"):
            with self.assertRaises(SystemExit):
                bs.api_path(path, v)

    def test_a_redirect_is_a_dead_session_and_is_never_followed(self):
        seen = []

        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302 if self.path == "/start" else 200)
                self.send_header("Location", "/stolen")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        real = urllib.request.Request
        with mock.patch.object(bs.urllib.request, "Request",
                               lambda url, **kw: real(url.replace("https", "http", 1), **kw)):
            with self.assertRaises(bs.Expired):
                bs.request(f"127.0.0.1:{server.server_port}", "/start", {"d2lSessionVal": "secret"})
        self.assertEqual(seen, ["/start"])


class Sending(unittest.TestCase):
    """Nothing is handed in or posted without the code from its own preview."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "essay.txt"
        self.file.write_text("my essay", encoding="utf-8")
        self.base = "/le/7/dropbox/folders/1"
        self.subs = []
        self.client = Fake({ENROLL: {"Items": [unit(7, "WRIT-150: A")]},
                            "/le/7/dropbox/folders/": [{"Id": 1, "Name": "Essay"}],
                            self.base: {"Id": 1, "Name": "Essay", "DueDate": iso(1)},
                            self.base + "/submissions/": self.subs})
        self.client.host = "brightspace.example.edu"
        self.sent = []

        def send(client, path, body, kind):
            self.sent.append((path, body))
            self.subs.append({"Submissions": [{"Id": 5 + len(self.subs), "SubmissionDate": iso(0), "Files": [
                {"FileId": 1, "FileName": "essay.txt"}]}]})

        self.click = True
        for name, stand_in in (("send", send), ("person_says_yes", lambda question: self.click)):
            patch = mock.patch.object(bs, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def submit(self, confirm=None):
        return run(bs.cmd_submit, self.client, course="WRIT", item="essay", files=[str(self.file)], confirm=confirm)[0]

    def test_a_preview_sends_nothing_and_its_code_sends_once(self):
        preview = self.submit()
        self.assertIn("NOTHING WAS SENT", preview)
        self.assertIn("essay.txt", preview)
        self.assertEqual(self.sent, [])
        code = self.code(preview)
        self.assertIn("SUBMITTED essay.txt", self.submit(code))
        self.assertEqual(len(self.sent), 1)
        self.assertIn(b"my essay", self.sent[0][1])
        with self.assertRaisesRegex(SystemExit, "Nothing was sent"):
            self.submit(code)  # the same code again would hand it in twice
        self.assertEqual(len(self.sent), 1)

    def code(self, preview):
        return bs.re.search(r"--confirm (\w{8})", preview).group(1)

    def test_the_right_code_without_a_click_sends_nothing(self):
        code = self.code(self.submit())
        self.click = False
        with self.assertRaisesRegex(SystemExit, "nothing was sent"):
            self.submit(code)
        self.assertEqual(self.sent, [])

    def test_hidden_files_and_keys_are_refused(self):
        for name in (".env", ".ssh/id_rsa", "server.pem"):
            self.file = self.file.parent / name
            self.file.parent.mkdir(exist_ok=True)
            self.file.write_text("secret", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "won't be uploaded"):
                self.submit()

    def test_a_changed_file_or_a_made_up_code_sends_nothing(self):
        code = self.code(self.submit())
        self.file.write_text("a different essay", encoding="utf-8")
        for wrong in (code, "yes", "00000000"):
            with self.assertRaisesRegex(SystemExit, "Nothing was sent"):
                self.submit(wrong)
        self.assertEqual(self.sent, [])

    def test_only_send_can_write(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertEqual(source.count("X-Csrf-Token"), 1)
        self.assertEqual(source.count("data=body"), 1)
        # Every path to send() or the group page goes through approved() first.
        for name in ("cmd_submit", "cmd_post"):
            body = source[source.index(f"def {name}("):]
            body = body[:body.index("\ndef ", 5)]
            sends = [body.index(s) for s in ("send(client", "submit_for_group(") if s in body]
            self.assertLess(body.index("if not approved("), min(sends))


class Extras(unittest.TestCase):
    def test_deadlines_missing_from_the_syllabus_files_get_flagged(self):
        self.assertTrue(bs.tracked("P2_Chair", ["Project 2 Chair"]))
        self.assertFalse(bs.tracked("Presentation Topics", ["Final Presentation"]))

    def test_calendar_and_captions(self):
        text = bs.ics([{"course": "A 1", "name": "Essay, part 1", "due": "2027-02-24T07:59:00.000Z", "course_id": 1,
                        "id": 2, "kind": "quiz"}])
        self.assertIn("SUMMARY:A 1: Essay\\, part 1\r\n", text)
        self.assertIn("DTSTART:20270224T075900Z\r\n", text)
        srt = "1\r\n00:00:01,000 --> 00:00:02,000\r\nHello\r\nclass\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nToday\r\n"
        self.assertEqual(bs.captions_text(srt), "Hello class\nToday")

    def test_recordings_are_found_at_any_depth(self):
        vid = "0a1b2c3d-0000-4000-8000-0123456789ab"
        toc = [{"Title": "Week 1", "Modules": [{"Topics": [
            {"Title": "Lecture 1", "Url": f"https://x.hosted.panopto.com/Panopto/Pages/Viewer.aspx?id={vid}"},
            {"Title": "Not one", "Url": "https://example.edu/a?id=1"}]}]}]
        self.assertEqual(bs.recordings(toc), {("x.hosted.panopto.com", vid): "Lecture 1"})


@unittest.skipUnless(sys.platform == "darwin", "the cookie cipher is macOS only")
class Session(unittest.TestCase):
    def test_decrypts_old_and_new_chrome_cookies(self):
        key = hashlib.pbkdf2_hmac("sha1", b"made-up", b"saltysalt", 1003, 16)
        size = bs.ctypes.c_size_t

        def encrypt(value):
            pad = 16 - len(value) % 16
            plain = value + bytes([pad]) * pad
            out, moved = bs.ctypes.create_string_buffer(len(plain) + 16), size(0)
            bs.ctypes.CDLL("/usr/lib/libSystem.dylib").CCCrypt(
                0, 0, 0, key, size(16), b" " * 16, plain, size(len(plain)),
                out, size(len(out)), bs.ctypes.byref(moved))
            return b"v10" + out.raw[:moved.value]

        host = "brightspace.example.edu"
        new = hashlib.sha256(host.encode()).digest() + b"abc123"
        self.assertEqual(bs.decrypt_cookie(key, host, encrypt(b"abc123")), "abc123")
        self.assertEqual(bs.decrypt_cookie(key, host, encrypt(new)), "abc123")

    def test_finds_the_school_used_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            for profile, host, used in (("Default", "old.example.edu", 1),
                                        ("Profile 3", ".learn.example.org", 9)):
                (Path(tmp) / profile).mkdir()
                con = sqlite3.connect(str(Path(tmp) / profile / "Cookies"), isolation_level=None)
                con.execute("create table cookies (name, host_key, last_access_utc, encrypted_value)")
                for name in bs.SESSION_COOKIES:
                    con.execute("insert into cookies values (?, ?, ?, '')", (name, host, used))
                # One of the two cookies isn't a Brightspace session, however recent.
                con.execute("insert into cookies values ('d2lSessionVal', 'fake.example.com', 99, '')")
                con.close()
            with mock.patch.object(bs, "CHROME", Path(tmp)), mock.patch.dict(bs.os.environ, clear=True):
                self.assertEqual(bs.find_session(),
                                 ("learn.example.org", Path(tmp) / "Profile 3/Cookies"))
                bs.os.environ["BRIGHTSPACE_HOST"] = "https://old.example.edu/d2l/home"
                self.assertEqual(bs.find_session()[0], "old.example.edu")


class Login(unittest.TestCase):
    """A real Chrome or Edge, signing in to a pretend school on this computer."""

    def setUp(self):
        if not bs.find_browser():
            if os.environ.get("CI"):
                self.fail("CI should have a browser")
            self.skipTest("no Chrome or Edge here")
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) \
            else tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(bs, "HOME", Path(tmp.name) / "home")
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_window_hands_back_only_the_session_cookies(self):
        class School(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                for c in ("d2lSessionVal=one", "d2lSecureSessionVal=two", "other=secret"):
                    self.send_header("Set-Cookie", c + "; Path=/; HttpOnly")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), School)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        asked = []
        got = bs.window_cookies("127.0.0.1", f"http://127.0.0.1:{server.server_port}/d2l/home",
                                lambda c: asked.append(c) or len(asked) > 1, wait=60,
                                extra=("--headless=new", "--no-sandbox"))
        self.assertEqual(got, {"d2lSessionVal": "one", "d2lSecureSessionVal": "two"})
        self.assertEqual(len(asked), 2)  # kept waiting until Brightspace accepted them

        with mock.patch.dict(os.environ):
            os.environ.pop("BRIGHTSPACE_HOST", None)
            bs.save_session("learn.example.org", got)
            self.assertEqual(bs.saved_session(), ("learn.example.org", got))
            if os.name == "posix":
                self.assertEqual((bs.HOME / "session.json").stat().st_mode & 0o777, 0o600)
            os.environ["BRIGHTSPACE_HOST"] = "another.example.edu"
            self.assertIsNone(bs.saved_session())
        run(lambda client, args: bs.cmd_logout(args), None)
        self.assertFalse((bs.HOME / "session.json").exists() or (bs.HOME / "browser").exists())


if __name__ == "__main__":
    unittest.main()
