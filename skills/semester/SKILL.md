---
name: semester
description: Keep the student's whole semester in files built from their syllabuses. Use when they share a syllabus, start a term, ask to plan their week, ask if they can miss a class, what they need on the final, or what a class's late, attendance or regrade rule is.
allowed-tools: Bash(coursework *), Bash(brightspace due *), Bash(brightspace content *), Bash(brightspace instructions *)
---

# Semester

Brightspace knows what got posted. The syllabus knows everything else: exams,
absences, weights and rules. This keeps both in `~/coursework`, one file per
class, so the answer comes from the syllabus and not from a guess.

| They ask | Run |
| --- | --- |
| What's due, what's this week | `coursework due --days 14`, `coursework week` |
| Can I skip Thursday? | `coursework attendance BISC` |
| What do I need on the final? | `coursework grade BISC --target 90` |
| Can I turn it in late? Can I get a regrade? | `coursework policy WRIT late`, `coursework policy WRIT regrade` |
| Put it all in my calendar | `coursework ics --out ~/Downloads/semester.ics` |

For anything due soon, run `brightspace due` too. Each one catches things the
other misses.

## Setting it up

1. Get the syllabuses. `brightspace content COURSE --dry-run` lists a class's
   files, or they can drop in the PDFs.
2. Read every page. The exam dates and the absence penalty are usually at the end.
3. Write `~/coursework/semester.yml` and one `~/coursework/courses/CODE.yml` per
   class, in the shape below.
4. Run `coursework check` and fix what it lists.
5. Show them the dates and ask about anything you couldn't find.

```yaml
# ~/coursework/semester.yml
term: "Spring 2027"
starts: 2027-01-11
ends: 2027-05-12
```

```yaml
# ~/coursework/courses/bisc-101.yml
code: "BISC 101"
title: "Cellular and Molecular Biology"
meets:
  - { days: [Mon, Wed], start: "10:00", end: "11:20", room: "ZHS 159", label: lecture }
instructor: { name: "Dr. Example", email: "example@school.edu", office_hours: "Tue 2 to 3pm" }
absences: { allowed: 2, used: 0, penalty: "Each one after that drops the grade a third of a letter" }
grading:
  - { name: "Midterm", weight: 30 }
  - { name: "Final", weight: 40 }
  - { name: "Labs", weight: 30, score: 92 }
deliverables:
  - { name: "Midterm", due: 2027-02-24, at: "10:00", type: exam, status: todo, source: "syllabus p7" }
policies:
  late: "Quote the syllabus's exact words here."
  regrade: "Quote it."
```

## Rules

- **Never guess a date, a weight or a rule.** Leave it out and tell them it's
  missing. A guess looks exactly like a fact once it's in the file.
- **Every date gets a `source`**: the page, or "said in class 2027-02-03".
- **Quote policies word for word.** The exception is usually in the exact wording.
- **Check the weekdays.** Professors reuse old syllabuses. If "Monday, Feb 24"
  isn't a Monday this year, every date in that table is suspect.
- `score` is a percent. For points, add `max`, like `score: 43, max: 50`.
- For contract grading set `grading_model: contract`. There's no average to
  work out, so count absences and missing work against the contract's own table.
- Mark something `status: done` once it's in, after checking `brightspace due`.
