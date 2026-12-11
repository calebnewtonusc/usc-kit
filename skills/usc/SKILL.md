---
name: usc
description: Look up USC things. Use for dining hall menus, how full the gym is, open study rooms, finding a class or section, professor ratings, campus events, clubs, a professor's email, or where a building is.
allowed-tools: Bash(usc *)
---

# USC

These read USC's public pages. No sign-in.

| They want | Run |
| --- | --- |
| What's for dinner | `usc menu village`, also `parkside` and `evk` |
| How packed the gym is | `usc gym` |
| A study room | `usc rooms leavey`, also `doheny` and `sel` |
| A class to take | `usc classes "photography" --term 20271` |
| Times and seats | `usc sections CSCI-102 --term 20271` |
| Is this professor good? | `usc prof "Last name"` |
| What's going on | `usc events`, or `usc events music` |
| Clubs | `usc clubs film` |
| Someone's email | `usc find "Name"` |
| Where a building is | `usc map SGM` |

Terms are the year plus 1 for spring, 2 for summer, 3 for fall: 20271 is Spring
2027. Add `--json` to filter, like by allergen or by time.

- The gym count has a time on it. Some areas stop updating, so say how old it is.
- Say how many ratings a professor has. Three reviews isn't much to go on.
- Seats change by the minute. WebReg is the real answer.
- A section marked D-clearance needs the department's OK before they can register.
- It can't register, book or order anything. Give them the link.
