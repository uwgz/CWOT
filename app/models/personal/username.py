"""CountWell Personal usernames (/jean.habimana/dashboard): from the email, else the name; letters and dots only.

    jean.habimana@gmail.com  -> jean.habimana, then habimana.jean, jn.habimana, …, then jean.habimana.a, …

A personal username always has a dot and a business username never does, so the two can't be confused."""
import re
import unicodedata
from itertools import product
from string import ascii_lowercase

USERNAME_RE = re.compile(r"^[a-z]+(?:\.[a-z]+)+$")     # letters, at least one dot, no dot at either end
MIN_LENGTH, MAX_LENGTH = 3, 40
WORD_MAX = 18                                           # each part, so two parts and a dot fit in MAX_LENGTH


def problem(text):
    """None if this can be a personal username, else what is wrong with it (taken or not is checked elsewhere)."""
    text = (text or "").strip().lower()
    if not USERNAME_RE.match(text) or not MIN_LENGTH <= len(text) <= MAX_LENGTH:
        return (f"Use {MIN_LENGTH}–{MAX_LENGTH} letters with at least one dot, like marie.uwera "
                "(no numbers, spaces or other signs).")
    return None


def _words(text):
    """'Jean-Habimana 2' -> ['jean', 'habimana'] (accents dropped: 'Émile' -> 'emile')."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return [w[:WORD_MAX] for w in re.split(r"[^a-z]+", text) if w]


def _short(word):
    """The first letter and the consonants: jean -> jn, habimana -> hbmn."""
    short = word[0] + "".join(c for c in word[1:] if c not in "aeiou")
    return short if len(short) >= 2 else word


def candidates(name, email):
    """Usernames to try, best first."""
    mail = _words((email or "").split("@")[0].split("+")[0])      # anything after + is a label, not a name
    names = _words(name)
    first = names[0] if names else (mail[0] if mail else "me")
    others = [w for w in (names[1:] or mail) if w != first]
    out = []
    if len(mail) >= 2:
        out.append(".".join(mail[:3]))                                # jean.habimana@… -> jean.habimana
    if others:
        last = others[-1]
        f, l, sf, sl = first, last, _short(first), _short(last)
        out += [f"{f}.{l}", f"{l}.{f}", f"{sf}.{l}", f"{f}.{sl}", f"{sf}.{sl}", f"{sl}.{sf}",
                f"{f}.{l[0]}", f"{f[0]}.{l}", f"{l}.{f[0]}", f"{l[0]}.{f}"]
        out += [f"{f}.{m}" for m in others[:-1]] + [f"{m}.{l}" for m in others[:-1]]    # middle names
    elif _short(first) != first:
        out.append(f"{first}.{_short(first)}")
    seen, good = set(), []
    for c in out:
        if c not in seen and problem(c) is None:
            seen.add(c)
            good.append(c)
    return good or [f"{first[:WORD_MAX]}.me"]


def _with_letters(base):
    """jean.habimana.a … .z, then .aa, .ab … (letters, never numbers)."""
    base = base[:MAX_LENGTH - 4]
    for size in (1, 2, 3):
        for letters in product(ascii_lowercase, repeat=size):
            yield f"{base}.{''.join(letters)}"


def pick(name, email, taken):
    """The first free username. taken(list of usernames) -> the ones already used."""
    tries = candidates(name, email)
    used = taken(tries)
    for c in tries:
        if c not in used:
            return c
    pool = list(_with_letters(tries[0]))
    for start in range(0, len(pool), 200):
        batch = pool[start:start + 200]
        used = taken(batch)
        for c in batch:
            if c not in used:
                return c
    raise RuntimeError("No free username")       # 26 + 676 + 17,576 people with the same name: never in practice
