"""Who is using the app. Decisions are tied to a login, never to a name someone types."""
import secrets, time
from . import config, db, desk

SESSIONS, FAILED, HOURS = {}, {}, 12
people = {p["id"]: p for p in db.STAFF}

def passwords():
    pairs = [x.split("=", 1) for x in config.STAFF_PASSWORDS.split(",") if "=" in x]
    return {k.strip(): v.strip() for k, v in pairs if v.strip()}

def ready():
    """An online copy must have a different password of 12 or more characters for each person, and a Gemini key."""
    p = passwords()
    return bool(config.API_KEY) and set(people) <= set(p) and len(set(p.values())) == len(p) and all(len(x) >= 12 for x in p.values())

def current(request):
    who, until = SESSIONS.get(request.cookies.get("desk", ""), (None, 0))
    if who and until > time.time(): return people[who]
    return None

class Refused(Exception): ...
def note(who, what): db.write({}, [desk.entry(desk.stamp(), people[who]["name"], what, "")]); desk.version += 1
def sign_in(who, password):
    """Wrong guesses slow down further guesses for that name. They never lock the real person out for long."""
    known, now = passwords(), time.time()
    if known or config.HOSTED:
        count, last = FAILED.get(who, (0, 0))
        if count >= 8 and now - last < 1: raise Refused("Too many wrong passwords. Wait a few seconds and try again.")
        if not (known.get(who) and secrets.compare_digest(password.encode(), known[who].encode())):
            if len(FAILED) > 1000: FAILED.clear()
            FAILED[who] = (count + 1, now)
            if who in people and count in (0, 7): note(who, "had a wrong password" if not count else "had many wrong passwords")
            raise Refused("That username and password don’t match.")
    elif who not in people: raise Refused("That username and password don’t match.")
    FAILED.pop(who, None)
    for t in [t for t, (_, until) in SESSIONS.items() if until < now]: SESSIONS.pop(t, None)
    token = secrets.token_urlsafe(32); SESSIONS[token] = (who, now + HOURS * 3600)
    note(who, "signed in")
    return token
