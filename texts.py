#!/usr/bin/env python3
"""
texts: find what your group chat decided. Reads iMessage on your Mac, and can't
send anything.

  texts on, texts off                   it's off until you turn it on
  texts chats [--days 14]               who you've been texting, newest first
  texts read CHAT [--days 14]           one chat, by group name or person
  texts search WORDS [--chat CHAT]      every message with those words
  texts links CHAT [--days 90]          links and files people shared

CHAT is any words from the group's name or the names of people in it. Needs Full
Disk Access for the app you run it from: System Settings, Privacy & Security.
"""
import argparse
import datetime as dt
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

MESSAGES = Path.home() / "Library/Messages/chat.db"
CONTACTS = Path.home() / "Library/Application Support/AddressBook/Sources"
ASK = ('set a to display dialog "Let your AI read your iMessages when you ask about them? It can\'t send anything. '
       'What it reads goes to the company that makes your AI." with title "USC kit" buttons {"Cancel", "Turn on"} '
       'default button "Cancel" cancel button "Cancel" giving up after 300\nif gave up of a then error "no answer"')
SWITCH = Path.home() / ".usc-kit/texts-on"
EPOCH = 978307200  # Messages counts from 2001, not 1970


def stop(message):
    sys.exit(f"texts: {message}")


def key(handle):
    """Last 10 digits of a phone number, or an email in lowercase."""
    digits = re.sub(r"\D", "", handle or "")
    return digits[-10:] if len(digits) >= 10 and "@" not in handle else (handle or "").lower()


def contacts():
    names = {}
    for file in CONTACTS.glob("*/AddressBook-v22.abcddb"):
        try:
            db = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)
            for table, column in (("ZABCDPHONENUMBER", "ZFULLNUMBER"), ("ZABCDEMAILADDRESS", "ZADDRESS")):
                for value, first, last, company in db.execute(
                        f"select t.{column}, r.ZFIRSTNAME, r.ZLASTNAME, r.ZORGANIZATION"
                        f" from {table} t join ZABCDRECORD r on t.ZOWNER = r.Z_PK"):
                    name = " ".join(p for p in (first, last) if p) or company
                    if value and name:
                        names.setdefault(key(value), name)
            db.close()
        except sqlite3.Error:
            continue
    return names


def body(text, blob):
    """A message's words. Newer macOS keeps most of them in an encoded blob."""
    if not text and blob:
        m = re.search(rb"NSString\x01[\x94-\x9f]\x84\x01\+", blob)
        if m:
            i, size = m.end() + 1, blob[m.end()]
            if size in (0x81, 0x82):
                width = 2 if size == 0x81 else 4
                size, i = int.from_bytes(blob[i:i + width], "little"), i + width
            text = blob[i:i + size].decode("utf-8", "replace")
    text = (text or "").replace("￼", "").strip()
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)


class Texts:
    def __init__(self):
        if sys.platform != "darwin":
            stop("this reads iMessage, so it only works on a Mac.")
        if not SWITCH.exists():
            stop("reading texts is off. The student can turn it on in setup. Until then, they can paste the chat.")
        try:
            self.db = sqlite3.connect(f"{MESSAGES.as_uri()}?mode=ro", uri=True)
            self.db.execute("select 1 from message limit 1")
        except sqlite3.Error:
            stop("can't open your messages. Turn on Full Disk Access for this app in System Settings, "
                 "Privacy & Security, then restart the app.")
        self.names = contacts()

    def who(self, handle):
        return self.names.get(key(handle)) or handle or "unknown"

    def chats(self, since):
        people = {}
        for chat, handle in self.db.execute(
                "select j.chat_id, h.id from chat_handle_join j join handle h on h.ROWID = j.handle_id"):
            people.setdefault(chat, []).append(self.who(handle))
        out = []
        for chat, name, handle, count, last in self.db.execute(
                "select c.ROWID, c.display_name, c.chat_identifier, count(*), max(m.date) from chat c"
                " join chat_message_join j on j.chat_id = c.ROWID join message m on m.ROWID = j.message_id"
                " where m.date > ? group by c.ROWID order by 5 desc", (since,)):
            members = sorted(set(people.get(chat, [])))
            out.append({"ids": [chat], "name": name or ", ".join(members) or self.who(handle), "people": members,
                        "messages": count, "last": when(last)})
        # The same person can be several chats (iMessage, SMS, an old number).
        merged = {}
        for c in out:
            same = merged.setdefault((c["name"], tuple(c["people"])), c)
            if same is not c:
                same["ids"] += c["ids"]
                same["messages"] += c["messages"]
        return list(merged.values())

    def pick(self, said, since):
        words = re.findall(r"\w+", said.lower())
        every = self.chats(since)
        for field in (lambda c: c["name"], lambda c: c["name"] + " " + " ".join(c["people"])):
            exact = [c for c in every if field(c).lower() == said.lower()]
            hits = exact or [c for c in every if words and all(w in field(c).lower() for w in words)]
            if len(hits) == 1:
                return hits[0]
            if hits:
                stop(f"{said!r} matches {len(hits)} chats. Say more of the name:\n  "
                     + "\n  ".join(c["name"][:90] for c in hits[:12]))
        stop(f"no chat matches {said!r} in that time. Try more days, or: texts chats")

    def messages(self, since, ids=None):
        where = f" and j.chat_id in ({','.join(map(str, ids))})" if ids else ""
        for rowid, date, mine, text, blob, handle, kind in self.db.execute(
                "select m.ROWID, m.date, m.is_from_me, m.text, m.attributedBody, h.id, m.associated_message_type"
                " from message m join chat_message_join j on j.message_id = m.ROWID"
                f" left join handle h on h.ROWID = m.handle_id where m.date > ?{where} order by m.date", (since,)):
            if kind:
                continue  # a heart or a thumbs up
            yield {"id": rowid, "at": when(date), "from": "me" if mine else self.who(handle), "text": body(text, blob)}

    def files(self, message):
        return [n for n, in self.db.execute(
            "select a.transfer_name from attachment a join message_attachment_join j on j.attachment_id = a.ROWID"
            " where j.message_id = ?", (message,)) if n and not n.endswith(".pluginPayloadAttachment")]


def when(date):
    return f"{dt.datetime.fromtimestamp(date / 1e9 + EPOCH):%Y-%m-%d %H:%M}"


def ago(days):
    return int((dt.datetime.now().timestamp() - days * 86400 - EPOCH) * 1e9)


def lines(rows):
    for r in rows:
        print(f"{r['at']}  {r['from']}: {r['text']}")


def cmd_chats(t, args):
    rows = [{k: c[k] for k in ("name", "people", "messages", "last")} for c in t.chats(ago(args.days))]
    return rows, lambda rows: [print(f"{c['last']}  {c['messages']:>5} messages  {c['name'][:80]}") for c in rows]


def cmd_read(t, args):
    chat = t.pick(args.chat, ago(args.days))
    rows = []
    for m in t.messages(ago(args.days), chat["ids"]):
        m["text"] = " ".join(p for p in [m["text"], *(f"[file: {f}]" for f in t.files(m["id"]))] if p)
        if m["text"]:
            rows.append(m)
    if len(rows) > args.limit:
        print(f"showing the newest {args.limit} of {len(rows)} messages. Use --limit for more.", file=sys.stderr)
    return rows[-args.limit:], lines


def cmd_search(t, args):
    words = [w.lower() for w in args.words]
    ids = t.pick(args.chat, ago(args.days))["ids"] if args.chat else None
    rows = [m for m in t.messages(ago(args.days), ids) if m["text"] and all(w in m["text"].lower() for w in words)]
    return rows[-args.limit:], lines


def cmd_links(t, args):
    rows = []
    for m in t.messages(ago(args.days), t.pick(args.chat, ago(args.days))["ids"]):
        for thing in re.findall(r"https?://[^\s<>\"]+", m["text"]) + [f"file: {f}" for f in t.files(m["id"])]:
            rows.append({"at": m["at"], "from": m["from"], "text": thing})
    return rows, lines


def main():
    ap = argparse.ArgumentParser(prog="texts", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    for name, run, days in (("chats", cmd_chats, 14), ("read", cmd_read, 14), ("search", cmd_search, 365),
                            ("links", cmd_links, 90)):
        p = sub.add_parser(name)
        p.set_defaults(run=run)
        if name in ("read", "links"):
            p.add_argument("chat")
        if name == "search":
            p.add_argument("words", nargs="+")
            p.add_argument("--chat")
        p.add_argument("--days", type=int, default=days)
        p.add_argument("--limit", type=int, default=200)
        p.add_argument("--json", action="store_true")
    for name in ("on", "off"):
        sub.add_parser(name)
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.cmd in ("on", "off"):
        if args.cmd == "on":
            if sys.platform != "darwin":
                stop("this reads iMessage, so it only works on a Mac.")
            # A click, so an AI can't turn this on by itself.
            if subprocess.run(["/usr/bin/osascript", "-e", ASK], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode:
                stop("nobody clicked Turn on, so reading texts stays off.")
            SWITCH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            SWITCH.write_text("")
        elif SWITCH.exists():
            SWITCH.unlink()
        print(f"Reading texts is {args.cmd}.")
        return
    rows, show = args.run(Texts(), args)
    if args.json:
        print(json.dumps([{k: v for k, v in r.items() if k != "id"} for r in rows], indent=1, ensure_ascii=False))
    elif rows:
        show(rows)
    else:
        print("Nothing found.")


if __name__ == "__main__":
    main()
