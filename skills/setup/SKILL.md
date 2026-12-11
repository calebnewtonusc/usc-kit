---
name: setup
description: Set up USC kit and let the student pick which extras they want. Use for "set up USC kit", "what can this do", a first run, or turning a feature on or off later.
---

# Set up USC kit

The basics already work: Brightspace, campus lookups and studying. Everything
below is off until they pick it. Never turn one on because it seems useful.

1. Check Brightspace with `brightspace whoami`. If they're not signed in, run
   `brightspace login` and let them sign in themselves.
2. Run `brightspace due --days 7` and show them, so they see it work first.
3. Ask which of these they want, all in one message, in plain words. Say what
   each one can see or change. None of them is a fine answer.

| Extra | What it means for them | Turn it on | Turn it off |
| --- | --- | --- | --- |
| Semester tracker | Reads their syllabuses into files in `~/coursework` | follow the semester skill | delete the folder |
| Memory | Remembers what they tell it, in `~/school-memory`, and loads it every chat | save one thing with `school-memory save` | delete the folder |
| Group chats (Mac) | Can read their iMessages when they ask. Can't send | `texts on`, then they click a popup | `texts off` |
| Due dates in their calendar | Makes a calendar file, or adds to Apple Reminders | `brightspace calendar` or `brightspace reminders` | delete them there |
| Extras pack | Research, diagrams, hackathons, writing checks | they type `/plugin install school-extras@usc-kit` | `/plugin uninstall school-extras@usc-kit` |
| Full setup (Mac) | Rules and safety checks that change how their AI acts everywhere | see below | `kit off NAME` |

4. Turn on only what they picked. Then list what's on and what's still off, and
   that they can say "set up USC kit" again to change it.

## The full setup

Only for someone who wants their whole AI set up, not only school. It's in the
`full-setup` folder of github.com/calebnewtonusc/usc-kit.

Ask which parts: `rules`, `skills`, `commands`, `hooks` (the safety checks) or
`brain` (a bigger memory). Run `bash kit/install.sh --with hooks,skills` with
the ones they picked, and `--dry-run` first so they can see it.

If it says STOPPED, they already have their own setup and nothing changed. Show
them what it found. Add `--add-to-mine` only if they still want it after that.

`--no-ask` lets the AI run commands without asking. Don't suggest it. If they
ask for it, tell them what it means before you use it.
