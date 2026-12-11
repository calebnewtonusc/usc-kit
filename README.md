# claude-brightspace

Ask Claude what's due, and it reads your Brightspace and tells you.

I built this for my own classes at USC after I found out about a lab assignment the day after it was due. It only existed as a Brightspace dropbox and wasn't in the syllabus, so nothing I had was tracking it.

```
> what's due this week, and did I turn in the lab?

Sun Dec 13 23:59  BISC 101     Lab 9 Post-Lab             submitted
Mon Dec 14 23:59  WRIT 150     Essay 3 Final Draft        not submitted
Tue Dec 15 09:00  BISC 101     Quiz 10                    no grade yet
```

(Made-up assignments. Yours come from your own account.)

## Install

Works on Mac, Windows and Linux. You need [Claude Code](https://claude.com/claude-code), Chrome or Edge, and [Python](https://www.python.org/downloads/) 3.9 or newer. In Claude Code, run these one at a time:

```
/plugin marketplace add calebnewtonusc/claude-brightspace
```

```
/plugin install brightspace@claude-brightspace
```

Start a new session, then sign in:

**Windows and Linux:** tell Claude "sign me in to Brightspace" and give it your school's Brightspace address. A browser window opens, you sign in there like normal, and it closes by itself. Claude never sees your password.

**Mac:** if you're already signed in to Brightspace in Chrome, skip that and ask "what's due this week?" It finds your school by itself. Your Mac will ask to let `security` use "Chrome Safe Storage". That's how it reads the Brightspace cookie. Type your Mac password in that popup, never in the chat. Allow asks you again each time. Always Allow stops asking, but then any program on your Mac can get that key the same way.

I've only used it on a real account at USC so far, on a Mac. The Windows and Linux sign-in is tested on real Windows and Linux machines against a pretend school. If your school breaks it, open an issue with the error.

## What you can ask

- "What's due in the next two weeks, and what haven't I turned in?"
- "What does the essay 3 assignment actually want? Read the linked doc too."
- "What did I get on the midterm, and what did the grader say?"
- "Did any of my professors post something this week?"
- "Download all the BISC slides and quiz me on chapter 4."

## Without Claude

It's one Python file with no packages to install, so it works on its own too:

```bash
git clone https://github.com/calebnewtonusc/claude-brightspace.git
```

```bash
python3 claude-brightspace/brightspace.py login brightspace.yourschool.edu
```

```bash
python3 claude-brightspace/brightspace.py due --days 14
```

On Windows, type `python` instead of `python3`. `--help` lists every command.

## What it does with your account

- **It only reads.** I left out the parts of my own version that submit files and post to discussions. A test fails if anyone adds a request that writes.
- **It uses two cookies**, the Brightspace session ones. They go to your school's Brightspace over https and nowhere else, and they're never printed.
- **On a Mac it reads them from Chrome** each time and saves nothing. If you use the sign-in window instead, they're saved in `.claude-brightspace` in your home folder. `brightspace logout` deletes that. Don't use the sign-in window on a shared or lab computer: anyone who can open that file can read your Brightspace until the session runs out, and while the window is open, other programs on that computer can connect to it.
- **On Windows it never touches your normal Chrome.** The sign-in window is a separate, empty browser profile.
- **Nothing runs in the background**, and there's no server. The only files it keeps are the ones you ask it to download.
- **Claude sees what it prints.** Grades, announcements and discussion posts become part of your chat, so they go to Anthropic like anything else you type. Posts include your classmates' names.

On a Mac, Chrome's key can open every cookie in Chrome, so read [brightspace.py](brightspace.py) before you trust it. The function that touches the key is `chrome_cookies`.

**Check your school's rules first.** Some schools don't allow connecting AI tools to their systems without approval, and D2L's own terms limit automated access. Check your class's AI policy too.

## What it misses

- Anything that's only in the syllabus, like exams and readings
- Discussion deadlines, unless you ask about that class's discussions
- Anything a professor hides from students. It says "unknown" or "not checked" when that happens

Want it in Claude Desktop, Cursor or ChatGPT? [RohanMuppa/brightspace-mcp-server](https://github.com/RohanMuppa/brightspace-mcp-server) does that.

## Tests

```bash
python3 -m unittest discover -s tests
```

MIT license. Not affiliated with D2L, Anthropic or USC.

---

All glory to God! ✝️❤️
