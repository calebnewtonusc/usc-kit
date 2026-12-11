#!/usr/bin/env python3
"""
brightspace: read your own Brightspace courses from the terminal.
Reads only. It can't submit, post or edit.

  brightspace login ADDRESS               sign in, in a browser window it opens.
                                          On a Mac with Chrome signed in to
                                          Brightspace you can skip this
  brightspace logout                      forget that sign-in
  brightspace whoami                      which school and account this reads
  brightspace courses [--all]             current courses and their ids
  brightspace due [--days 14]             assignments and quizzes coming up, plus
                                          recent ones you haven't turned in
  brightspace grades [COURSE]             every released grade
  brightspace news [--days 7]             announcements from every course
  brightspace instructions COURSE ITEM    what one assignment asks, with links
  brightspace feedback COURSE ITEM        your grade and the grader's comments
  brightspace files COURSE ITEM           download an assignment's attachments
                                          and the files you submitted
  brightspace content COURSE [--dry-run]  download every file in a course
  brightspace discuss COURSE [TOPIC]      discussion topics, or one topic's posts
  brightspace get PATH                    raw JSON, e.g. /le/123456/news/

COURSE is a name or an id (WRIT, "BISC 101", 123456). ITEM and TOPIC are any
words from the name. Two matches print both and stop. It never guesses.

Needs Python 3.9 or newer, and Chrome or Edge. No packages to install.

  BRIGHTSPACE_HOST      your school's address, if you use more than one
  BRIGHTSPACE_PROFILE   on a Mac, the Chrome profile to read, e.g. "Profile 1"
"""
import argparse
import base64
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

HOME = Path.home() / ".claude-brightspace"
CHROME = Path.home() / "Library/Application Support/Google/Chrome"
SESSION_COOKIES = ("d2lSessionVal", "d2lSecureSessionVal")
# Versions these calls were checked against. A school without one gets its latest.
KNOWN_GOOD = {"le": "1.75", "lp": "1.43"}
DOWNLOADS = "~/Downloads/brightspace"


class Expired(Exception):
    """Brightspace didn't accept the session."""


class Forbidden(Exception):
    """The session works, but the course hides this one thing from students."""


def stop(message):
    sys.exit(f"brightspace: {message}")


# ---------------------------------------------------------------- session

def host_only(value):
    """"https://brightspace.example.edu/d2l/home" -> "brightspace.example.edu"."""
    host = re.sub(r"^https?://", "", value.strip().lower()).split("/")[0].lstrip(".")
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
        stop(f"{value!r} isn't a web address")
    return host


def read_cookie_db(db, query, args=()):
    # Chrome holds the live file open, so read a private copy that's deleted
    # as soon as the query is done.
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "Cookies"
        shutil.copy(db, copy)
        con = sqlite3.connect(str(copy))
        try:
            return con.execute(query, args).fetchall()
        finally:
            con.close()


def find_session():
    """(host, cookie file) for the Brightspace you used most recently.

    Every Brightspace uses the same two cookie names, so the cookies say which
    school this is and which Chrome profile it's signed in on. Each host only
    ever gets its own cookies back.
    """
    want_host = os.environ.get("BRIGHTSPACE_HOST")
    want_host = host_only(want_host) if want_host else None
    profile = os.environ.get("BRIGHTSPACE_PROFILE")
    dbs = [CHROME / profile / "Cookies"] if profile else sorted(CHROME.glob("*/Cookies"))
    best = None
    for db in dbs:
        try:
            rows = read_cookie_db(
                db, "select host_key, max(last_access_utc) from cookies where name in (?, ?)"
                    " group by host_key having count(distinct name) = 2", SESSION_COOKIES)
        except PermissionError:
            stop("macOS blocked reading Chrome's folder. Give your terminal or Claude "
                 "Full Disk Access in System Settings, Privacy & Security, then rerun.")
        except (OSError, sqlite3.Error):
            continue
        for host, used in rows:
            host = host.lstrip(".")
            if want_host and host != want_host:
                continue
            if best is None or used > best[0]:
                best = (used, host, db)
    if best is None:
        where = want_host or "your school's Brightspace"
        stop(f"no Chrome profile on this Mac is signed in to {where}. "
             "Sign in there in Chrome, then rerun. Or run: brightspace login ADDRESS")
    return host_only(best[1]), best[2]


def aes_cbc_decrypt(key, data):
    """AES-128-CBC with Chrome's fixed IV, through the CommonCrypto macOS ships.

    In process on purpose: handing the key to an openssl command would put it
    in the process list, where any program on the Mac can read it.
    """
    lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
    size = ctypes.c_size_t
    lib.CCCrypt.argtypes = [ctypes.c_uint32] * 3 + [
        ctypes.c_char_p, size, ctypes.c_char_p, ctypes.c_char_p, size,
        ctypes.c_char_p, size, ctypes.POINTER(size)]
    out, moved = ctypes.create_string_buffer(len(data) + 16), size(0)
    status = lib.CCCrypt(1, 0, 0, key, len(key), b" " * 16, data, len(data),
                         out, len(out), ctypes.byref(moved))
    if status:
        raise ValueError(f"CCCrypt status {status}")
    return out.raw[:moved.value]


def decrypt_cookie(key, host_key, blob):
    if blob[:3] != b"v10":
        raise ValueError("unknown cookie format")
    raw = aes_cbc_decrypt(key, blob[3:])
    raw = raw[:-raw[-1]]
    # Newer Chrome puts a hash of the host in front of the value.
    digest = hashlib.sha256(host_key.encode()).digest()
    return (raw[32:] if raw.startswith(digest) else raw).decode("ascii")


def chrome_cookies(host, db):
    """The two session cookies for this one host, and nothing else Chrome has."""
    rows = read_cookie_db(
        db, "select name, host_key, encrypted_value from cookies"
            " where name in (?, ?) and host_key in (?, ?)", (*SESSION_COOKIES, host, "." + host))
    try:
        secret = subprocess.run(
            ["security", "find-generic-password", "-w", "-s", "Chrome Safe Storage"],
            check=True, capture_output=True).stdout.strip()
    except subprocess.CalledProcessError:
        stop("the Mac Keychain didn't hand over Chrome's key. Rerun and choose Allow.")
    key = hashlib.pbkdf2_hmac("sha1", secret, b"saltysalt", 1003, 16)
    try:
        return {name: decrypt_cookie(key, host_key, blob) for name, host_key, blob in rows}
    except (ValueError, IndexError):
        stop("couldn't read Chrome's Brightspace cookie. Chrome may have changed how it "
             "stores them, so please open an issue.")


def signed_out(host, db):
    if db is None:
        stop(f"the sign-in to {host} ran out. Run: brightspace login")
    # Chrome writes cookies to disk every few seconds. One that's been stuck for
    # hours leaves a live session in your tabs and an expired one in the file.
    stale = (time.time() - db.stat().st_mtime) / 3600
    running = subprocess.run(["pgrep", "-xq", "Google Chrome"]).returncode == 0
    if running and stale > 1:
        stop(f"Chrome hasn't saved its cookies in {stale:.0f} hours. Quit Chrome, "
             "reopen it, then rerun.")
    stop(f"signed out of {host}. Open it in Chrome ({db.parent.name}), sign in, then rerun.")


# ---------------------------------------------------------------- login window
#
# Chrome on Windows encrypts cookies so that only Chrome can read them, and this
# doesn't try to get around that. It opens a separate browser window with its own
# empty profile, you sign in to your school there, and it asks that window for the
# two session cookies through Chrome's documented DevTools protocol.

def find_browser():
    if sys.platform == "darwin":
        spots = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    elif os.name == "nt":
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        spots = [str(Path(root) / app) for app in (r"Google\Chrome\Application\chrome.exe",
                                                   r"Microsoft\Edge\Application\msedge.exe")
                 for root in roots if root]
    else:
        spots = [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "microsoft-edge",
                                           "chromium", "chromium-browser")]
    return next((s for s in spots if s and Path(s).exists()), None)


class DevTools:
    """Just enough of a WebSocket to ask our own browser window one question."""

    def __init__(self, port, path):
        self.sock = socket.create_connection(("127.0.0.1", port), 10)
        self.file, self.id = self.sock.makefile("rb"), 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        if b" 101 " not in self.file.readline():
            raise ConnectionError("the browser refused the connection")
        while self.file.readline().strip():
            pass

    def read(self, n):
        got = self.file.read(n)
        if len(got) < n:
            raise ConnectionError("the window closed")
        return got

    def call(self, name):
        self.id += 1
        body, mask = json.dumps({"id": self.id, "method": name}).encode(), os.urandom(4)
        # Every message sent here is under 126 bytes, so one length byte is enough.
        self.sock.sendall(bytes([0x81, 0x80 | len(body)]) + mask
                          + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
        while True:
            message, last = b"", False
            while not last:
                first, size = self.read(2)
                if size in (126, 127):
                    size = int.from_bytes(self.read(2 if size == 126 else 8), "big")
                part, last = self.read(size), bool(first & 0x80)
                if first & 0x0F == 8:
                    raise ConnectionError("the window closed")
                message += part
            reply = json.loads(message)
            if reply.get("id") == self.id:
                return reply.get("result") or {}

    def close(self):
        self.file.close()
        self.sock.close()


def window_cookies(host, url, works, wait=600, extra=()):
    """Open a sign-in window and return its session cookies once works(cookies)."""
    browser = find_browser()
    if not browser:
        stop("couldn't find Chrome or Edge. Install one, then rerun.")
    profile = HOME / "browser"
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    ready = profile / "DevToolsActivePort"
    if ready.exists():
        ready.unlink()
    proc = subprocess.Popen(
        [browser, f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
         "--no-default-browser-check", *extra, url],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tools, until = None, time.time() + wait
    try:
        for _ in range(120):
            lines = ready.read_text().split() if ready.exists() else []
            if len(lines) == 2:
                break
            time.sleep(0.25)
        else:
            stop("the sign-in window didn't start. If one is already open, close it, then rerun.")
        tools = DevTools(int(lines[0]), lines[1])
        while time.time() < until:
            found = {c["name"]: c["value"] for c in tools.call("Storage.getCookies").get("cookies", [])
                     if c["name"] in SESSION_COOKIES and c["domain"].lstrip(".") == host}
            if len(found) == 2 and works(found):
                return found
            time.sleep(1)
        stop("nobody signed in for 10 minutes, so the window closed. Rerun when you're ready.")
    except (ConnectionError, socket.timeout):
        stop("the sign-in window closed before you were signed in. Rerun to try again.")
    finally:
        if tools:
            try:
                tools.call("Browser.close")
            except (OSError, ValueError):
                pass
            tools.close()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def save_session(host, cookies):
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = HOME / "session.tmp"
    if tmp.exists():
        tmp.unlink()
    # Readable by you only. On Windows your user folder already is.
    with os.fdopen(os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump({"host": host, "cookies": cookies}, f)
    tmp.replace(HOME / "session.json")


def saved_session():
    try:
        s = json.loads((HOME / "session.json").read_text())
        host, cookies = host_only(s["host"]), {n: str(s["cookies"][n]) for n in SESSION_COOKIES}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    want = os.environ.get("BRIGHTSPACE_HOST")
    return (host, cookies) if not want or host_only(want) == host else None


def cmd_login(args):
    said = args.address or os.environ.get("BRIGHTSPACE_HOST") or (saved_session() or [None])[0]
    if not said:
        stop("say your school's Brightspace address, e.g. brightspace login brightspace.example.edu")
    host = host_only(said)
    versions = pick_versions(json.loads(request(host, "/d2l/api/versions/")))

    def works(cookies):
        try:
            request(host, api_path("/lp/users/whoami", versions), cookies)
            return True
        except Expired:
            return False

    print(f"Opening {host}. Sign in there and the window closes by itself.", file=sys.stderr, flush=True)
    save_session(host, window_cookies(host, f"https://{host}/d2l/home", works))
    cmd_whoami(Client(), args)


def cmd_logout(args):
    if HOME.exists():
        shutil.rmtree(HOME)
    print("Forgot the saved sign-in.")


# ---------------------------------------------------------------- requests

class NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would carry the Cookie header to whatever host a redirect names.
    # An expired session redirects to the school's login, so treat any redirect
    # as signed out and never follow it.
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def request(host, path, cookies=None, timeout=30):
    """One GET. There's no other method in this file."""
    headers = {"User-Agent": "claude-brightspace"}
    if cookies:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    try:
        with OPENER.open(urllib.request.Request(f"https://{host}{path}", headers=headers),
                         timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as err:
        if err.code in (301, 302, 303, 307, 308, 401, 403):
            raise Expired() from err
        raise


def api_path(path, versions):
    """"/le/123/news/" -> "/d2l/api/le/1.75/123/news/". A version you typed stays."""
    path = path[len("/d2l/api"):] if path.startswith("/d2l/api/") else path
    # No % before the ?, so an encoded ".." or "/" can't slip by and be decoded later.
    m = re.fullmatch(r"/(le|lp)/(?:(\d+\.\d+)/)?([\w/.-]*(?:\?[\w=&%.,:+-]*)?)", path, re.ASCII)
    if not m or "//" in path or ".." in path:
        stop(f"can't use path {path!r}. It should look like /le/123456/news/")
    product, version, rest = m.groups()
    return f"/d2l/api/{product}/{version or versions[product]}/{rest}"


def pick_versions(products):
    out = dict(KNOWN_GOOD)
    for p in products:
        code = str(p.get("ProductCode"))
        if code in out and out[code] not in p.get("SupportedVersions", []):
            out[code] = p["LatestVersion"]
    return out


class Client:
    def __init__(self):
        saved = saved_session()
        if saved:
            (self.host, self.cookies), self.db = saved, None
        elif sys.platform == "darwin":
            self.host, self.db = find_session()
            self.cookies = chrome_cookies(self.host, self.db)
        else:
            stop("not signed in yet. Run: brightspace login ADDRESS (your school's Brightspace address)")
        self.versions = pick_versions(json.loads(request(self.host, "/d2l/api/versions/")))

    def raw(self, path, timeout=120):
        full = api_path(path, self.versions)
        try:
            return request(self.host, full, self.cookies, timeout)
        except Expired:
            # A 403 can mean one hidden page or a dead session. whoami tells
            # them apart, so one locked folder never reads as signed out.
            try:
                request(self.host, api_path("/lp/users/whoami", self.versions), self.cookies)
            except Expired:
                signed_out(self.host, self.db)
            raise Forbidden(path) from None

    def get(self, path):
        return json.loads(self.raw(path, 30))


def maybe(client, path):
    """(data, True), or (None, False) when the course hides it from students."""
    try:
        return client.get(path), True
    except Forbidden:
        return None, False
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None, False
        raise


# ---------------------------------------------------------------- text and time

def clean(text):
    """Course text without the control bytes that could drive your terminal."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", str(text or "")).strip()


class Page(HTMLParser):
    """Instructor HTML as readable text, plus every link in it."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.text, self.links, self.url, self.label = [], [], None, []
        self.feed((html or "")[:2_000_000])
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4"):
            self.text.append("\n- " if tag == "li" else "\n")
        if tag == "a":
            self.url, self.label = dict(attrs).get("href"), []

    def handle_data(self, data):
        self.text.append(re.sub(r"\s+", " ", data))
        if self.url:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.url:
            url = clean(self.url)
            self.links.append({"label": " ".join(clean("".join(self.label)).split()) or url, "url": url})
            self.url = None


def rich(body):
    """A D2L {Text, Html} body -> (text, links). Links only survive in the Html."""
    body = body or {}
    page = Page(body.get("Html"))
    text = clean(body.get("Text")) or clean("".join(page.text))
    return re.sub(r"[ \t]*\n\s*", "\n", text), page.links


def when(stamp):
    return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


def local(stamp):
    return f"{when(stamp).astimezone():%a %b %d %H:%M}" if stamp else "no date"


def show(rows, as_json, printer):
    if as_json:
        print(json.dumps(rows, indent=1))
    else:
        printer(rows)


# ---------------------------------------------------------------- courses

def course_code(org):
    """"20263_13102 BISC-101: Cells" -> "BISC 101". Falls back to the full name."""
    for text in (org.get("Name"), org.get("Code")):
        m = re.search(r"(?<![A-Za-z])([A-Z]{2,6})[-_ ]?(\d{2,5}[A-Z]{0,3})(?![A-Za-z0-9])", text or "")
        if m:
            return f"{m.group(1)} {m.group(2)}"
    return clean(org.get("Name"))


def current_only(items, now):
    """Drop courses that ended, are closed, or belong to an older term.

    Some schools never close a course: no end date, still active, a year later.
    When names start with a term code like 20263_, only the newest term counts.
    """
    def live(i):
        a = i.get("Access") or {}
        end = when(a.get("EndDate"))
        return a.get("IsActive", True) and a.get("CanAccess", True) and not (end and end < now)

    def term(i):
        m = re.match(r"(\d{5,6})[_.-]", i["OrgUnit"].get("Name") or "")
        return m.group(1) if m else None

    items = [i for i in items if live(i)]
    newest = max((t for t in map(term, items) if t), default=None)
    return [i for i in items if term(i) in (None, newest)]


def courses(client, everything=False):
    items, mark = [], ""
    while True:
        page = client.get(f"/lp/enrollments/myenrollments/?orgUnitTypeId=3&pageSize=100{mark}")
        items += page.get("Items", [])
        info = page.get("PagingInfo") or {}
        if not info.get("HasMoreItems"):
            break
        mark = f"&bookmark={info['Bookmark']}"
    if not everything:
        items = current_only(items, dt.datetime.now(dt.timezone.utc))
    return [{"id": i["OrgUnit"]["Id"], "course": course_code(i["OrgUnit"]),
             "name": clean(i["OrgUnit"].get("Name"))} for i in items]


def every_course(client, read):
    """read(course) -> (rows, hidden) for each current course, a few at a time."""
    with ThreadPoolExecutor(4) as pool:
        done = list(pool.map(read, courses(client)))
    return [r for rows, _ in done for r in rows], [h for _, hidden in done for h in hidden]


def squash(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def find_courses(client, said):
    """Every course unit a name means. A lecture and its lab share one name."""
    rows = courses(client)
    if said.isdigit():
        return [c for c in rows if c["id"] == int(said)] or [
            {"id": int(said), "course": said, "name": said}]
    q = squash(said)
    hits = [c for c in rows if q and squash(c["course"]).startswith(q)] or [
        c for c in rows if q and q in squash(c["name"])]
    labels = sorted({c["course"] for c in hits})
    if len(labels) > 1:
        stop(f"{said!r} matches {', '.join(labels)}. Say which.")
    if not hits:
        stop(f"no current course matches {said!r}. You have: "
             + ", ".join(sorted({c['course'] for c in rows})))
    return hits


def pick(said, rows, noun):
    """The one row whose name holds every word said. An exact name wins."""
    def words(t):
        return re.findall(r"[a-z0-9]+", clean(t).lower())
    if said.isdigit() and any(r["id"] == int(said) for r in rows):
        return next(r for r in rows if r["id"] == int(said))
    q = words(said)
    hits = [r for r in rows if q and words(r["name"]) == q] or [
        r for r in rows if q and all(w in words(r["name"]) for w in q)]
    if len(hits) == 1:
        return hits[0]
    listing = "\n  ".join(f"{r['name']} ({r['id']})" for r in hits or rows) or "(none)"
    stop(f"{said!r} matches {len(hits) or 'no'} {noun}s. "
         + ("Use more of the name, or the id:" if hits else "There are:") + f"\n  {listing}")


def find_folder(client, course, item):
    rows = []
    for c in find_courses(client, course):
        folders, _ = maybe(client, f"/le/{c['id']}/dropbox/folders/")
        rows += [{"id": f["Id"], "name": clean(f["Name"]), "ou": c["id"]} for f in folders or []]
    row = pick(item, rows, "assignment")
    return f"/le/{row['ou']}/dropbox/folders/{row['id']}"


# ---------------------------------------------------------------- commands

def cmd_whoami(client, args):
    me = client.get("/lp/users/whoami")
    print(clean(f"{me.get('FirstName')} {me.get('LastName')}"), "at", client.host)


def cmd_courses(client, args):
    show(courses(client, args.all), args.json,
         lambda rows: [print(f"{c['id']:<9} {c['course']:<12} {c['name']}") for c in rows])


def assignment_status(client, ou, folder):
    # Types 2 and 3 are handed in on paper or watched in person, so an empty
    # folder there says nothing about whether you did it.
    if folder.get("SubmissionType") in (2, 3):
        return "in person"
    subs, ok = maybe(client, f"/le/{ou}/dropbox/folders/{folder['Id']}/submissions/")
    if not ok:
        return "unknown"
    return "submitted" if any(s.get("Submissions") for s in subs) else "not submitted"


def quizzes(client, ou):
    page, ok = maybe(client, f"/le/{ou}/quizzes/")
    rows = []
    while page:
        rows += page.get("Objects", [])
        nxt = page.get("Next")
        page = client.get(nxt[nxt.index("/d2l/api/"):]) if nxt else None
    return rows, ok


def cmd_due(client, args):
    now = dt.datetime.now(dt.timezone.utc)
    span = dt.timedelta(days=args.days)

    def read(c):
        rows, hidden, ou = [], [], c["id"]
        folders, ok = maybe(client, f"/le/{ou}/dropbox/folders/")
        if not ok:
            hidden.append(f"{c['course']} assignments")
        for f in folders or []:
            due = f.get("DueDate") or (f.get("Availability") or {}).get("EndDate")
            if not due or not now - span <= when(due) <= now + span:
                continue
            status = assignment_status(client, ou, f)
            if when(due) < now and status in ("submitted", "in person"):
                continue
            rows.append({"course": c["course"], "kind": "assignment", "name": clean(f["Name"]),
                         "due": due, "status": status, "course_id": ou, "id": f["Id"]})
        tests, ok = quizzes(client, ou)
        if not ok:
            hidden.append(f"{c['course']} quizzes")
        tests = [(q, q.get("DueDate") or q.get("EndDate")) for q in tests if q.get("IsActive", True)]
        tests = [(q, due) for q, due in tests if due and now - span <= when(due) <= now + span]
        grades = (maybe(client, f"/le/{ou}/grades/values/myGradeValues/")[0] or []) if tests else []
        graded = {str(g.get("GradeObjectIdentifier")) for g in grades}
        for q, due in tests:
            has_grade = str(q.get("GradeItemId")) in graded
            if when(due) < now and has_grade:
                continue
            limit = q.get("SubmissionTimeLimit") or {}
            rows.append({"course": c["course"], "kind": "quiz", "name": clean(q["Name"]), "due": due,
                         "status": "graded" if has_grade else "no grade yet",
                         "minutes": limit.get("TimeLimitValue") if limit.get("IsEnforced") else None,
                         "course_id": ou, "id": q["QuizId"]})
        return rows, hidden

    rows, hidden = every_course(client, read)
    rows.sort(key=lambda r: when(r["due"]))

    def table(rows):
        for r in rows:
            late = "  PAST DUE" if when(r["due"]) < now else ""
            print(f"{local(r['due'])}  {r['course']:<12} {r['name'][:48]:<48}  {r['status']}{late}")
        if not rows:
            print(f"Nothing with a due date on Brightspace within {args.days} days.")
    show(rows, args.json, table)
    if hidden:
        print("not checked, the course hides it: " + ", ".join(hidden), file=sys.stderr)


def cmd_grades(client, args):
    out = []
    for c in find_courses(client, args.course) if args.course else courses(client):
        values, ok = maybe(client, f"/le/{c['id']}/grades/values/myGradeValues/")
        rows = []
        for g in values or []:
            num, den = g.get("PointsNumerator"), g.get("PointsDenominator")
            rows.append({"name": clean(g.get("GradeObjectName")), "shown": clean(g.get("DisplayedGrade")),
                         "points": num, "out_of": den,
                         "weight": g.get("WeightedDenominator"),
                         "percent": round(100 * num / den, 1) if num is not None and den else None})
        out.append({"course": c["course"], "course_id": c["id"], "hidden": not ok, "grades": rows})

    def table(out):
        for c in out:
            print(f"{c['course']} ({c['course_id']})")
            if not c["grades"]:
                print("  hidden by the course" if c["hidden"] else "  nothing released yet")
            for g in c["grades"]:
                pct = "" if g["percent"] is None else f"{g['percent']:g}%"
                print(f"  {g['name'][:44]:<44} {g['shown']:<14} {pct}")
    show(out, args.json, table)


def cmd_news(client, args):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=args.days)

    def read(c):
        rows = []
        items, ok = maybe(client, f"/le/{c['id']}/news/")
        for n in items or []:
            date = n.get("StartDate") or n.get("CreatedDate")
            if not date or n.get("IsPublished") is False or when(date) < since:
                continue
            text, links = rich(n.get("Body"))
            rows.append({"course": c["course"], "date": date, "title": clean(n.get("Title")),
                         "text": text, "links": links,
                         "attachments": [clean(a.get("FileName")) for a in n.get("Attachments") or []]})
        return rows, [] if ok else [c["course"]]

    rows, hidden = every_course(client, read)
    rows.sort(key=lambda r: when(r["date"]), reverse=True)

    def table(rows):
        for r in rows:
            print(f"{r['course']}  {local(r['date'])}  {r['title']}\n{r['text']}")
            print_extras(r)
            print()
        if not rows:
            print(f"No announcements in the last {args.days} days.")
    show(rows, args.json, table)
    if hidden:
        print("not checked, the course hides it: " + ", ".join(hidden), file=sys.stderr)


def print_extras(row):
    for link in row["links"]:
        label = "" if link["label"] == link["url"] else f"{link['label']}: "
        print(f"  link: {label}{link['url']}")
    for name in row["attachments"]:
        print(f"  attached: {name}")


def cmd_instructions(client, args):
    f = client.get(find_folder(client, args.course, args.item))
    text, links = rich(f.get("CustomInstructions"))
    row = {"name": clean(f.get("Name")), "due": f.get("DueDate"),
           "out_of": (f.get("Assessment") or {}).get("ScoreDenominator"), "text": text,
           "links": links + [{"label": clean(a.get("LinkName")), "url": clean(a.get("Href"))}
                             for a in f.get("LinkAttachments") or []],
           "attachments": [clean(a.get("FileName")) for a in f.get("Attachments") or []]}

    def table(r):
        points = f", {r['out_of']:g} points" if r["out_of"] else ""
        print(f"{r['name']}  (due {local(r['due'])}{points})\n")
        print(r["text"] or "No written instructions.")
        print_extras(r)
    show(row, args.json, table)


def submitted_files(client, base):
    entries, _ = maybe(client, f"{base}/submissions/")
    return [{"name": clean(f["FileName"]), "date": s.get("SubmissionDate"),
             "path": f"{base}/submissions/{s['Id']}/files/{f['FileId']}"}
            for e in entries or [] for s in e.get("Submissions") or [] for f in s.get("Files") or []]


def cmd_feedback(client, args):
    base = find_folder(client, args.course, args.item)
    folder = client.get(base)
    entries, ok = maybe(client, f"{base}/submissions/")
    if not ok:
        stop("the course hides this assignment's feedback")
    notes = [e["Feedback"] for e in entries or [] if e.get("Feedback")]
    out_of = (folder.get("Assessment") or {}).get("ScoreDenominator")
    rows = []
    for n in notes:
        text, links = rich(n.get("Feedback"))
        rows.append({"score": n.get("Score"), "out_of": out_of, "text": text, "links": links,
                     "attachments": [clean(a.get("FileName")) for a in n.get("Files") or []]})

    def table(rows):
        print(clean(folder.get("Name")))
        for r in rows:
            print(f"score: {'none' if r['score'] is None else r['score']} / {out_of or '?'}")
            # Labeled, because a grader once typed "submission empty" and Claude
            # read it as the state of the folder while the files sat right there.
            print(f"grader's comment: {r['text'] or 'none'}")
            print_extras(r)
        if not rows:
            print("No feedback released.")
        mine = submitted_files(client, base)
        for f in mine:
            print(f"you submitted: {f['name']}, {local(f['date'])}")
        if not mine:
            print("you submitted: no files")
    show(rows, args.json, table)


def safe_name(name):
    # Names come from other people. A slash or ".." would write outside the folder.
    name = re.sub(r'[\\/:*?"<>|\n\t]+', "_", clean(name)).lstrip(".")
    stem, dot, ext = name.rpartition(".")
    name = f"{stem[:100]}.{ext[:10]}" if dot and stem else name[:110]
    # Windows drops a trailing dot or space, and won't open a file called CON.
    name = name.rstrip(". ") or "_"
    return "_" + name if re.match(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name, re.I) else name


def save(client, path, dest):
    if dest.exists() and dest.stat().st_size:
        print(f"have    {dest}")
        return
    try:
        data = client.raw(path)
    except (Forbidden, urllib.error.URLError) as err:
        print(f"skipped {dest.name}: {'hidden from students' if isinstance(err, Forbidden) else err}",
              file=sys.stderr)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    print(f"got     {dest} ({len(data):,} bytes)")


def cmd_files(client, args):
    base = find_folder(client, args.course, args.item)
    folder = client.get(base)
    out = Path(args.out).expanduser() / safe_name(folder.get("Name"))
    attached = folder.get("Attachments") or []
    mine = submitted_files(client, base)
    for a in attached:
        save(client, f"{base}/attachments/{a['FileId']}", out / safe_name(a["FileName"]))
    for f in mine:
        save(client, f["path"], out / "submitted" / safe_name(f["name"]))
    if not attached and not mine:
        print("No attachments, and nothing submitted.")


def cmd_content(client, args):
    for c in find_courses(client, args.course):
        out = Path(args.out).expanduser() / safe_name(f"{c['course']} {c['id']}")
        toc, ok = maybe(client, f"/le/{c['id']}/content/toc")
        if not ok:
            print(f"{c['name']}: hides its content list", file=sys.stderr)
            continue
        taken = set()

        def walk(modules, here):
            for m in modules or []:
                folder = here / safe_name(m.get("Title"))
                for t in m.get("Topics") or []:
                    if t.get("TypeIdentifier") != "File":
                        print(f"link    {clean(t.get('Title'))}: {clean(t.get('Url'))}")
                        continue
                    name = unquote((t.get("Url") or "").split("/")[-1]) or t.get("Title")
                    dest = folder / safe_name(name)
                    if dest in taken:
                        dest = folder / safe_name(f"{t['TopicId']} {name}")
                    taken.add(dest)
                    if args.dry_run:
                        print(f"file    {dest}")
                    else:
                        save(client, f"/le/{c['id']}/content/topics/{t['TopicId']}/file", dest)
                walk(m.get("Modules"), folder)

        walk(toc.get("Modules"), out)


def cmd_discuss(client, args):
    topics = []
    for c in find_courses(client, args.course):
        forums, ok = maybe(client, f"/le/{c['id']}/discussions/forums/")
        if not ok:
            print(f"{c['name']}: hides its discussions", file=sys.stderr)
        for f in forums or []:
            base = f"/le/{c['id']}/discussions/forums/{f['ForumId']}/topics/"
            for t in maybe(client, base)[0] or []:
                topics.append({"id": t["TopicId"], "name": clean(t["Name"]), "forum": clean(f["Name"]),
                               "due": t.get("EndDate"), "path": f"{base}{t['TopicId']}/posts/"})
    if not args.topic:
        show(topics, args.json, lambda rows: [
            print(f"{t['id']:<9} {t['forum']} / {t['name']}  ({local(t['due'])})") for t in rows]
            or print("No discussion topics."))
        return
    posts = client.get(pick(args.topic, topics, "topic")["path"])
    rows = [{"id": p["PostId"], "reply_to": p.get("ParentPostId"), "by": clean(p.get("PostingUserDisplayName")),
             "date": p.get("DatePosted"), "subject": clean(p.get("Subject")),
             "text": rich(p.get("Message"))[0]} for p in posts if not p.get("IsDeleted")]

    def table(rows):
        for r in rows:
            reply = f", reply to {r['reply_to']}" if r["reply_to"] else ""
            print(f"[{r['id']}{reply}] {r['by']}, {local(r['date'])}: {r['subject']}\n{r['text']}\n")
        if not rows:
            print("No posts. Some topics hide them until you've posted yourself.")
    show(rows, args.json, table)


def cmd_get(client, args):
    print(json.dumps(client.get(args.path), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="brightspace", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def add(name, run, *positional, js=True):
        p = sub.add_parser(name)
        p.set_defaults(run=run)
        for arg in positional:
            p.add_argument(arg.rstrip("?"), nargs="?" if arg.endswith("?") else None)
        if js:
            p.add_argument("--json", action="store_true")
        return p

    add("login", cmd_login, "address?", js=False)
    add("logout", cmd_logout, js=False)
    add("whoami", cmd_whoami, js=False)
    add("courses", cmd_courses).add_argument("--all", action="store_true")
    add("due", cmd_due).add_argument("--days", type=int, default=14)
    add("grades", cmd_grades, "course?")
    add("news", cmd_news).add_argument("--days", type=int, default=7)
    add("instructions", cmd_instructions, "course", "item")
    add("feedback", cmd_feedback, "course", "item")
    add("files", cmd_files, "course", "item", js=False).add_argument("--out", default=DOWNLOADS)
    content = add("content", cmd_content, "course", js=False)
    content.add_argument("--out", default=DOWNLOADS)
    content.add_argument("--dry-run", action="store_true")
    add("discuss", cmd_discuss, "course", "topic?")
    add("get", cmd_get, "path", js=False)
    args = ap.parse_args(argv)
    # A Windows console isn't UTF-8 by default, and course names aren't all ASCII.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        if args.run in (cmd_login, cmd_logout):
            args.run(args)
        else:
            args.run(Client(), args)
    except Forbidden:
        stop("the course hides that from students")
    except urllib.error.HTTPError as err:
        stop(f"Brightspace answered {err.code} for {err.url}")
    except (urllib.error.URLError, TimeoutError) as err:
        stop(f"couldn't reach Brightspace: {getattr(err, 'reason', err)}")


if __name__ == "__main__":
    main()
