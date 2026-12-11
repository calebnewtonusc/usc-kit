#!/usr/bin/env python3
"""
usc: USC's public pages from the terminal. No sign-in, and it only reads.

  usc menu [HALL] [--date YYYY-MM-DD]   dining halls: village, parkside, evk
  usc gym                               how full the gyms are right now
  usc rooms [LIBRARY]                   open study rooms today: leavey, doheny, sel
  usc classes QUERY [--term 20271]      find a course, with open seats
  usc sections COURSE [--term 20271]    times, professors and seats: CSCI-102
  usc prof NAME                         RateMyProfessors ratings and reviews
  usc events [QUERY]                    what's on this week, or a search
  usc clubs QUERY                       student orgs
  usc find NAME                         a professor's or office's email
  usc map PLACE                         where a building is

Terms are the year plus 1 spring, 2 summer, 3 fall. Add --json for raw data.
"""
import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from html import unescape
from urllib.parse import quote, quote_plus, urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HALLS = {"village": "university-village", "parkside": "parkside", "evk": "evk"}
LIBRARIES = {"leavey": 2895, "doheny": 2893, "sel": 13141}
# Keys the gym and map pages hand to every visitor's browser. Not secrets.
GYM_KEY = "D2A34F88-54D5-472A-8325-8B3E15C1B5EE"
MAP_KEY = "0001085cc708b9cef47080f064612ca5"


def stop(message):
    sys.exit(f"usc: {message}")


def fetch(url, body=None, **headers):
    headers = {"User-Agent": "Mozilla/5.0", **{k.replace("_", "-"): v for k, v in headers.items()}}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        stop(f"{url.split('/')[2]} answered {err.code}. The site may have changed.")
    except (urllib.error.URLError, TimeoutError) as err:
        # The Python that comes with a Mac is too old for some sites' encryption.
        # curl ships with Mac, Windows and most Linux, and isn't.
        if body is None and "SSL" in str(err) and shutil.which("curl"):
            done = subprocess.run(["curl", "-sSfL", "--max-time", "30", url], capture_output=True)
            if done.returncode == 0:
                return done.stdout.decode("utf-8", "replace")
        stop(f"couldn't reach {url.split('/')[2]}: {getattr(err, 'reason', err)}")


def get(url, body=None, **headers):
    text = fetch(url, body, **headers)
    try:
        return json.loads(text) if text.strip() else None
    except ValueError:
        stop(f"{url.split('/')[2]} sent something unexpected. The site may have changed.")


def clean(text):
    text = re.sub(r"<[^>]+>", " ", unescape(str(text or "")))
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text)).strip()


def campus_now():
    """The time at USC, wherever the laptop is."""
    try:
        return dt.datetime.now(ZoneInfo("America/Los_Angeles"))
    except ZoneInfoNotFoundError:  # Windows doesn't carry time zones
        return dt.datetime.now()


def term(args):
    if args.term:
        return args.term
    now = dt.date.today()
    # From October on, people looking up classes are picking next spring's.
    if now.month >= 10:
        return f"{now.year + 1}1"
    return f"{now.year}{1 if now.month < 5 else 2 if now.month < 8 else 3}"


def cmd_menu(args):
    day = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    halls = [h for k, h in HALLS.items() if not args.hall or args.hall.lower() in (k, h)]
    if not halls:
        stop(f"no dining hall called {args.hall!r}. Try: {', '.join(HALLS)}")
    out = []
    for hall in halls:
        data = get(f"https://hospitality.usc.edu/wp-json/hsp-api/v1/get-res-dining-menus/{hall}"
                   f"?y={day.year}&m={day.month:02}&d={day.day:02}") or {}
        for i, meal in enumerate(data.get("meals") or []):
            for s in meal.get("stations") or []:
                out.append({"hall": hall, "meal": ("Breakfast", "Brunch", "Lunch", "Dinner")[i] if i < 4 else "Other",
                            "station": clean(s.get("station")), "items": [
                                {"item": clean(m.get("item")), "allergens": m.get("allergens") or [],
                                 "diet": m.get("preferences") or []} for m in s.get("menu") or []]})
    return out


def print_menu(rows):
    last = None
    for r in rows:
        if (r["hall"], r["meal"]) != last:
            last = (r["hall"], r["meal"])
            print(f"\n{r['hall']}, {r['meal']}")
        print(f"  {r['station']}: " + ", ".join(i["item"] for i in r["items"]))


def cmd_gym(args):
    return [{"gym": clean(a["FacilityName"]), "area": clean(a["LocationName"]), "people": a["LastCount"],
             "capacity": a["TotalCapacity"], "closed": a["IsClosed"], "updated": a["LastUpdatedDateAndTime"][:16]}
            for a in get("https://goboardapi.azurewebsites.net/api/FacilityCount/GetCountsByAccount"
                         f"?AccountAPIKey={GYM_KEY}") or []]


def print_gym(rows):
    for a in rows:
        full = "closed" if a["closed"] else f"{a['people']} of {a['capacity']}"
        print(f"{a['gym'][:30]:<30} {a['area'][:34]:<34} {full:<12} as of {a['updated'].replace('T', ' ')}")


def cmd_rooms(args):
    picked = {k: v for k, v in LIBRARIES.items() if not args.library or args.library.lower() == k}
    if not picked:
        stop(f"no library called {args.library!r}. Try: {', '.join(LIBRARIES)}")
    here, out = campus_now(), []
    today, now = here.date(), here.strftime("%Y-%m-%d %H:%M:%S")
    for library, lid in picked.items():
        page = fetch(f"https://libcal.usc.edu/spaces?lid={lid}")
        names = dict(re.findall(r'resourceNameIdMap\["eid_(\d+)"\] = "([^"]+)"', page))
        body = urlencode({"lid": lid, "gid": 0, "eid": -1, "seat": 0, "seatId": 0, "zone": 0, "start": today,
                          "end": today + dt.timedelta(days=1), "pageIndex": 0, "pageSize": 18}).encode()
        grid = get("https://libcal.usc.edu/spaces/availability/grid", body, X_Requested_With="XMLHttpRequest",
                   Referer=f"https://libcal.usc.edu/spaces?lid={lid}")
        open_at = {}
        for s in grid.get("slots") or []:
            if not s.get("className") and s["start"] >= now:
                open_at.setdefault(s["itemId"], []).append(s["start"][11:16])
        out += [{"library": library, "room": json.loads(f'"{names[str(i)]}"') if str(i) in names else f"room {i}",
                 "open": times, "book": f"https://libcal.usc.edu/spaces?lid={lid}"} for i, times in open_at.items()]
    return out


def print_rooms(rows):
    for r in rows:
        print(f"{r['library']:<8} {r['room'][:36]:<36} open at {', '.join(r['open'])}")
    for link in sorted({r["book"] for r in rows}):
        print(f"book: {link}")


def cmd_classes(args):
    data = get(f"https://classes.usc.edu/api/Search/Basic?termCode={term(args)}&searchTerm={quote(args.query)}") or {}
    return [{"course": c["scheduledCourseCode"]["courseHyphen"], "title": clean(c["name"]), "units": c["courseUnits"],
             "seats_left": c.get("remainingSectionSeats"), "seats": c.get("sectionSeatCount"),
             "about": clean(c.get("description"))} for c in data.get("courses") or []]


def print_classes(rows):
    for c in rows:
        print(f"{c['course']:<10} {c['title'][:54]:<54} {c['seats_left']} of {c['seats']} seats left")


def cmd_sections(args):
    code = re.sub(r"[\s-]", "", args.course.upper())
    data = get(f"https://classes.usc.edu/api/Courses/Course?termCode={term(args)}&courseCode={quote(code)}") or {}
    return [{"section": s["sisSectionId"], "type": s["rnrMode"], "topic": clean(s.get("name")),
             "times": [f"{t.get('dayCode')} {t.get('startTime')}-{t.get('endTime')}" for t in s.get("schedule") or []],
             "professors": [f"{i.get('firstName')} {i.get('lastName')}" for i in s.get("instructors") or []],
             "taken": s["registeredSeats"], "seats": s["totalSeats"], "units": s["units"],
             "needs_d_clearance": s.get("hasDClearance"), "goes_with": s.get("linkCode")}
            for s in data.get("sections") or [] if not s.get("isCancelled")]


def print_sections(rows):
    for s in rows:
        flag = "  D-clearance" if s["needs_d_clearance"] else ""
        print(f"{s['section']}  {s['type'][:10]:<10} {', '.join(s['times'])[:34]:<34} "
              f"{', '.join(s['professors'])[:28]:<28} {s['taken']}/{s['seats']}{flag}")


def cmd_prof(args):
    query = """query($text: String!, $school: ID!) { newSearch { teachers(query: {text: $text, schoolID: $school}, first: 5) {
      edges { node { firstName lastName department avgRating avgDifficulty numRatings wouldTakeAgainPercent legacyId
        ratings(first: 4) { edges { node { class date clarityRating difficultyRating grade comment } } } } } } } }"""
    data = get("https://www.ratemyprofessors.com/graphql", json.dumps({"query": query, "variables": {
        "text": args.name, "school": "U2Nob29sLTEzODE="}}).encode(),  # USC
        Content_Type="application/json", Authorization="Basic dGVzdDp0ZXN0")  # what the site itself sends
    edges = (((data or {}).get("data") or {}).get("newSearch") or {}).get("teachers", {}).get("edges") or []
    return [{"name": f"{n['firstName']} {n['lastName']}", "department": n["department"], "rating": n["avgRating"],
             "difficulty": n["avgDifficulty"], "ratings": n["numRatings"],
             "would_take_again": None if (n["wouldTakeAgainPercent"] or -1) < 0 else round(n["wouldTakeAgainPercent"]),
             "link": f"https://www.ratemyprofessors.com/professor/{n['legacyId']}",
             "reviews": [{**e["node"], "comment": clean(e["node"]["comment"]), "date": e["node"]["date"][:10]}
                         for e in n["ratings"]["edges"]]} for n in (e["node"] for e in edges)]


def print_prof(rows):
    for p in rows:
        again = "" if p["would_take_again"] is None else f", {p['would_take_again']}% would take again"
        print(f"{p['name']}, {p['department']}: {p['rating']}/5, difficulty {p['difficulty']}, "
              f"{p['ratings']} ratings{again}\n  {p['link']}")
        for r in p["reviews"]:
            print(f"  {r['date']} {r['class']} ({r['clarityRating']}/5): {r['comment'][:300]}")


def cmd_events(args):
    today = dt.date.today()
    url = (f"https://calendar.usc.edu/api/2/events/search?search={quote_plus(args.query)}&pp=100&days=90" if args.query
           else f"https://calendar.usc.edu/api/2/events?start={today}&end={today + dt.timedelta(days=7)}&pp=100")
    rows = []
    for e in (get(url) or {}).get("events") or []:
        e = e["event"]
        when = (e.get("event_instances") or [{}])[0].get("event_instance") or {}
        rows.append({"title": clean(e["title"]), "start": (when.get("start") or "")[:16],
                     "where": clean(e.get("location_name")), "link": e.get("localist_url")})
    return sorted(rows, key=lambda r: r["start"])


def print_events(rows):
    for e in rows:
        print(f"{e['start'].replace('T', ' '):<17} {e['title'][:60]:<60} {e['where'][:40]}")


def cmd_clubs(args):
    page = fetch(f"https://engage.usc.edu/club_signup?search={quote_plus(args.query)}&view=all")
    rows = []
    for item in re.findall(r'<li[^>]*class="[^"]*list-group-item.*?</li>', page, re.S):
        name = re.search(r'<h2[^>]*media-heading.*?<a[^>]*href="([^"]*)"[^>]*>(.*?)</a>', item, re.S)
        about = re.search(r'<p[^>]*class="[^"]*noOutlineOnFocus[^"]*"[^>]*>(.*?)</p>', item, re.S)
        if name:
            rows.append({"club": clean(name.group(2)), "about": re.sub(r"^Mission\s*", "", clean(about and about.group(1))),
                         "link": clean(name.group(1))})
    return rows


def print_clubs(rows):
    for c in rows:
        print(f"{c['club']}  {c['link']}\n  {c['about'][:200]}")


def cmd_find(args):
    data = get("https://uscdirectory.usc.edu/web/directory/faculty-staff/proxy.php?basic=" + quote(args.name),
               X_Requested_With="XMLHttpRequest", Referer="https://uscdirectory.usc.edu/web/directory/faculty-staff/")
    def one(p, key):
        return clean((p.get(key) or [""])[0])
    return [{"name": one(p, "displayname"), "title": one(p, "title"), "department": one(p, "departmentnumber"),
             "email": one(p, "mail"), "phone": one(p, "telephonenumber")} for p in data or [] if isinstance(p, dict)]


def print_find(rows):
    for p in rows[:25]:
        print(f"{p['name'][:30]:<30} {p['email']:<30} {p['title'][:40]}, {p['department']}")


def cmd_map(args):
    data = get(f"https://api.concept3d.com/search?map=1928&q={quote(args.place)}&tzOffset=420&page=1&ppage=10&key={MAP_KEY}",
               Origin="https://maps.usc.edu", Referer="https://maps.usc.edu/")
    return [{"place": clean(p["name"]), "lat": p.get("lat"), "lng": p.get("lng"),
             "link": f"https://www.google.com/maps/search/?api=1&query={p.get('lat')},{p.get('lng')}"}
            for p in (data or {}).get("data") or []]


def print_map(rows):
    for p in rows:
        print(f"{p['place'][:60]:<60} {p['link']}")


COMMANDS = {  # name: (run, print, arguments)
    "menu": (cmd_menu, print_menu, ["hall?", "--date"]), "gym": (cmd_gym, print_gym, []),
    "rooms": (cmd_rooms, print_rooms, ["library?"]), "classes": (cmd_classes, print_classes, ["query", "--term"]),
    "sections": (cmd_sections, print_sections, ["course", "--term"]), "prof": (cmd_prof, print_prof, ["name"]),
    "events": (cmd_events, print_events, ["query?"]), "clubs": (cmd_clubs, print_clubs, ["query"]),
    "find": (cmd_find, print_find, ["name"]), "map": (cmd_map, print_map, ["place"])}


def main():
    ap = argparse.ArgumentParser(prog="usc", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    for name, (_, _, arguments) in COMMANDS.items():
        p = sub.add_parser(name)
        for a in arguments:
            p.add_argument(a.rstrip("?"), **({"nargs": "?"} if a.endswith("?") else {}))
        p.add_argument("--json", action="store_true")
    args = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    run, show, _ = COMMANDS[args.cmd]
    rows = run(args)
    if args.json:
        print(json.dumps(rows, indent=1))
    elif rows:
        show(rows)
    else:
        print("Nothing found.")


if __name__ == "__main__":
    main()
