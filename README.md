# USC kit

For USC students: your AI, but it knows your classes. It reads your Brightspace, your syllabuses and your group chat, then answers like someone who's been in class with you.

I go to USC and built this for my own classes after I found out about a lab assignment the day after it was due. It only existed as a Brightspace dropbox and wasn't in the syllabus, so nothing I had was tracking it.

```
> what's due this week, and did I turn in the lab?

Sun Dec 13 23:59  BISC 101     Lab 9 Post-Lab             submitted
Mon Dec 14 23:59  WRIT 150     Essay 3 Final Draft        not submitted
Tue Dec 15 09:00  BISC 101     Quiz 10                    no grade yet
```

(Made-up assignments. Yours come from your own account.)

## What you can ask

- "What's due in the next two weeks, and what haven't I turned in?"
- "What does essay 3 actually want? Read the linked doc too."
- "Can I skip Thursday? What do I need on the final for an A?"
- "Download the BISC slides and quiz me on chapter 4."
- "What did my group decide, and what has nobody taken?"
- "Submit this to the WP3 assignment."
- "How full is the gym, what's for dinner, and is there a study room open?"

## Install

You need [Python](https://www.python.org/downloads/) 3.9 or newer and Chrome or Edge. Works on Mac, Windows and Linux. No browser extension.

### Claude Code

Run these one at a time, then start a new session and say "set up USC kit":

```
/plugin marketplace add calebnewtonusc/usc-kit
```

```
/plugin install school@usc-kit
```

It shows you what's due, then asks which extras you want: the semester tracker, memory, reading your group chats, calendar, the extras pack or the full setup. They're all off until you pick them.

Already have your own Claude setup? This is the one to use. It sits next to your stuff and doesn't touch your CLAUDE.md, hooks, skills or permissions. Claude Code adds a couple of lines to your settings to turn it on, and this takes it back off:

```
/plugin uninstall school@usc-kit
```

```
/plugin marketplace remove usc-kit
```

### Codex, Cursor, Gemini or Claude Desktop

```bash
git clone https://github.com/calebnewtonusc/usc-kit.git
```

See which apps it finds, then connect yours by name. On Windows, type `python` instead of `python3`.

```bash
python3 usc-kit/connect.py
```

```bash
python3 usc-kit/connect.py codex
```

I've tested it in Claude Code and Codex. Cursor, Gemini and Claude Desktop get the same connector, but I haven't tried those yet.

### Sign in

**Windows and Linux:** say "sign me in to Brightspace." A browser window opens, you sign in with your USC account like normal, and it closes by itself. The AI never sees your password.

**Mac:** if you're already signed in to Brightspace in Chrome, skip that and just ask. Your Mac will ask to let `security` use "Chrome Safe Storage", which is how it reads the Brightspace cookie. Type your Mac password in that popup, never in the chat. Allow asks you again each time. Always Allow stops asking, but then any program on your Mac can get that key the same way.

## Never used any of this before?

There's a full setup for a Mac with nothing on it. It's everything above plus my rules, safety checks, writing checks and five levels to get good at building with AI. Open Codex in the ChatGPT app and paste:

> Download github.com/calebnewtonusc/usc-kit into a folder called usc-kit in my home folder, then follow full-setup/kit/START-HERE.md

Codex does the installing and asks which parts you want. You click a few windows and type your Mac password when the Mac asks. If you already have your own Claude or Codex setup, it stops and changes nothing. It lives in [full-setup](full-setup).

## What's in it

| Tool | What it does | Where |
| --- | --- | --- |
| `brightspace` | Due dates, grades, feedback, files, linked Google slides, lecture captions, discussions, submitting | Anywhere |
| `coursework` | Exams, absences, "what do I need on the final" and class rules, from your syllabuses | Anywhere |
| `school-memory` | Remembers how you learn, what you keep missing and who your teammates are | Anywhere |
| `texts` | Finds what your group chat decided and the links people shared. Can't send | Mac |
| `usc` | Dining, gym, study rooms, classes, professors, events, clubs | Anywhere |

It also teaches the AI how to study with you, run a group project and set up your semester. Those are in [skills](skills).

There's an extras pack too, with research, diagrams, hackathons and cutting AI-sounding writing:

```
/plugin install school-extras@usc-kit
```

More free kits I made: [getting disability accommodations](https://github.com/calebnewtonusc/accommodations-kit), [applying to anything](https://github.com/calebnewtonusc/apply-kit), and [college apps](https://github.com/calebnewtonusc/college-app-kit).

## Submitting

Nothing gets handed in by surprise. The first time, it only shows you a preview: the assignment, the files, and whether it goes in as you or your group. It sends only with a code from that preview, and the code stops working if a file changes. Then a popup on your screen asks one last time, and only a click there sends it. That stops an AI that gets ahead of itself. It can't stop one you've given full control of your computer. After that it checks Brightspace's own list to make sure it landed.

Group submissions use the real submit page in a hidden browser and install [Playwright](https://playwright.dev) the first time.

## What it can see

Read this part before you install.

- **Whatever the AI reads goes to the company that makes it**, like anything else in your chat. That includes grades, announcements, discussion posts with classmates' names, and any texts you ask about.
- **There's no server.** I can't see anything.
- **Texts are off until you turn them on** with a click on your screen, and read only. On a Mac it also needs Full Disk Access, which you turn on yourself.
- **It uses two Brightspace cookies**, which only go to USC's Brightspace. On a Mac it reads them from Chrome and saves nothing. The sign-in window saves them in `.usc-kit` in your home folder, and `brightspace logout` deletes them.
- **Don't use the sign-in window on a shared or lab computer.** Anyone who can open that file can get into your Brightspace until the session runs out, and other programs can connect to the window while it's open.
- On a Mac, Chrome's key can open every cookie in Chrome, so read `chrome_cookies` in [brightspace.py](brightspace.py) before you trust it.

**Check USC's rules first.** USC's AI policy says not to connect AI tools to its systems without approval, and Brightspace's own terms limit automated access. USC didn't make or approve this. Check each class's AI policy too. What you turn in is on you.

## What doesn't work

- I've only used it on my own account, on a Mac. The Windows and Linux sign-in is tested on real machines, but not with a USC login yet.
- Lecture captions need Panopto. None of my classes use it, so that's only tested with made-up recordings.
- Submitting worked in my own version. I haven't handed in a real assignment with this one yet, so check the assignment page after your first.
- Anything a professor hides says "unknown" or "not checked".

If something breaks, open an issue with the error.

## Tests

```bash
python3 -m unittest discover -s tests
```

MIT license, except a few extras that carry their own in their folders. Not affiliated with D2L, Anthropic, OpenAI or USC.

---

All glory to God! ✝️❤️
