"""Conservative photo identity variants; never treat a search hit as proof."""
import re
import unicodedata
from datetime import date


def normal(value):
    return ' '.join(''.join(c.casefold() if c.isalnum() else ' ' for c in unicodedata.normalize('NFKD', str(value or '')) if not unicodedata.combining(c)).split())


def name_variant(a, b):
    """Only structural variations of at least two name components."""
    x, y = normal(a).split(), normal(b).split()
    if min(len(x), len(y)) < 2:
        return False
    if ''.join(x) == ''.join(y):
        return True
    # Rotating surname/given name order (including hyphenated names).
    if any(''.join(x[i:] + x[:i]) == ''.join(y) for i in range(1, len(x))):
        return True
    # A documented longer name can contain a shorter two-token display name.
    if len(x) > len(y):
        x, y = y, x
    return len(x) < len(y) and (x == y[:len(x)] or x == y[-len(x):])


def name_queries(display, full=None):
    result = []
    def add(value):
        value = str(value or '').strip()
        if value and value.casefold() not in {q.casefold() for q in result}:
            result.append(value)
    add(full); add(display)
    for value in (full, display):
        if not value:
            continue
        tokens = normal(value).split()
        add(' '.join(tokens))
        if len(tokens) >= 3:
            add(tokens[0] + ' ' + ''.join(tokens[1:]))
            add(''.join(tokens[:-1]) + ' ' + tokens[-1])
        if len(tokens) >= 2:
            add(' '.join(tokens[1:] + tokens[:1]))
            add(' '.join(tokens[-1:] + tokens[:-1]))
            add(tokens[-1])
    return result[:9]


def iso_dob(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        return None


def photo_url(candidate):
    for field in ('strThumb', 'strCutout'):
        value = candidate.get(field)
        if isinstance(value, str) and re.fullmatch(r'https://r2\.thesportsdb\.com/images/media/player/(thumb|cutout)/[A-Za-z0-9_-]+\.(png|jpg|jpeg|webp)', value):
            return value
    return None


def known_lookup_hint(display, club, country):
    # The verified full provider record is not returned by either spelling of
    # this player's search. This is a lookup hint only, not a published mapping.
    # The live profile must still pass every identity check.
    if normal(club) == 'brentford' and normal(country) in {'south korea', 'korea republic', 'republic of korea', 'korean republic'} and any(name_variant(display, name) for name in ('Kim Ji-soo', 'Ji-Soo Kim')):
        return '34258844'
    return None
