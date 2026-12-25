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
    if len(x) >= len(y):
        return False
    if x == y[:len(x)] or x == y[-len(x):]:
        return True
    # Preserve exact first and last names while omitting documented middle names.
    if x[0] == y[0] and x[-1] == y[-1]:
        it=iter(y)
        return all(any(token == part for part in it) for token in x)
    return False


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


def club_identity(value):
    parts=normal(value).split()
    while parts and parts[0] in {'fc','afc','cf','sc'}:parts.pop(0)
    while parts and parts[-1] in {'fc','afc','cf','sc'}:parts.pop()
    return ' '.join(parts)


def country_identity(value):
    n=normal(value)
    return {'usa':'united states','us':'united states','united states of america':'united states','korea republic':'south korea','republic of korea':'south korea','korean republic':'south korea','korea south':'south korea'}.get(n,n)


def position_group(value):
    n=normal(value)
    if n in {'1','goalkeeper','keeper','gk'}: return 1
    if n in {'2','defender','centre back','center back','left back','right back','full back','wing back','central defender'}: return 2
    if n in {'3','midfielder','central midfield','central midfielder','defensive midfielder','defensive midfield','attacking midfielder','attacking midfield','left midfielder','right midfielder'}: return 3
    if n in {'4','forward','striker','centre forward','center forward','left winger','right winger','winger','left wing','right wing','second striker'}: return 4
    return None


def shirt_number(value):
    s=str(value).strip()
    return int(s) if re.fullmatch(r'[0-9]{1,3}',s) and 0<int(s)<=999 else None


# Search endpoint may omit the correct result. These individually confirmed
# provider IDs are candidates ONLY, never a forced actor mapping or photo.
# Current club, nation, name and identity still have to pass validation.
_LOOKUP_HINTS=(
    ('Kim Ji-soo','brentford','south korea','34258844'),
    ('Gaga Slonina','chelsea','united states','34184096'),
    ('Joshua Acheampong','chelsea','england','34234235'),
    ('Reece James','chelsea','england','34170138'),
    ('Wesley Fofana','chelsea','france','34172848'),
    ('Alex Scott','bournemouth','england','34192695'),
    ('António Silva','bournemouth','portugal','34200488'),
    ('Julio Soler','bournemouth','argentina','34236945'),
    ('Rayan','bournemouth','brazil','34235442'),
    ('Savinho','tottenham hotspur','brazil','34216794'),
)


def known_lookup_hint(display, club, country):
    for name,team,nation,sid in _LOOKUP_HINTS:
        if club_identity(club)==team and country_identity(country)==nation and (normal(display)==normal(name) or (sid=='34258844' and name_variant(display,name))):
            return sid
    return None


# The provider's public biographies explicitly identify these nicknames.
# Only expose the alias if the live full profile still has all corroborating
# identity fields. A caller must additionally confirm the actor's nation and
# unique shirt number (or exact DOB), not merely a similar sounding name.
_DOCUMENTED_ALIASES={
    '34184096':('Gabriel Slonina','chelsea','united states',44,'2004-05-15',('Gaga Slonina',)),
    '34216794':('Sávio','tottenham hotspur','brazil',17,'2004-04-10',('Savinho',)),
}


def documented_aliases(profile):
    entry=_DOCUMENTED_ALIASES.get(str(profile.get('idPlayer')))
    if not entry:return ()
    name,club,nation,shirt,dob,aliases=entry
    if (normal(profile.get('strPlayer'))==normal(name) and normal(profile.get('strSport'))=='soccer' and club_identity(profile.get('strTeam'))==club and country_identity(profile.get('strNationality'))==nation and shirt_number(profile.get('strNumber'))==shirt and iso_dob(profile.get('dateBorn'))==dob and normal(profile.get('strStatus'))!='retired'):
        return aliases
    return ()


def club_match_key(value):
    key=club_identity(value).replace(" and "," ")
    aliases={
        "brighton":"brighton hove albion", "man united":"manchester united",
        "man utd":"manchester united", "man city":"manchester city",
        "newcastle":"newcastle united", "newcastle utd":"newcastle united",
        "tottenham":"tottenham hotspur", "spurs":"tottenham hotspur",
        "wolves":"wolverhampton wanderers", "wolverhampton":"wolverhampton wanderers",
        "nottm forest":"nottingham forest", "west ham":"west ham united",
        "leeds":"leeds united", "leeds utd":"leeds united",
        "psg":"paris saint germain", "paris sg":"paris saint germain",
        "inter":"inter milan", "internazionale":"inter milan",
    }
    return aliases.get(key,key)


def candidate_name_hint(left,right):
    """For retrieval only. An exact ID lookup must still pass identity checks."""
    a,b=normal(left),normal(right)
    if not a or not b:return False
    if a==b or name_variant(a,b):return True
    x,y=a.split(),b.split()
    if len(x)<2 or len(y)<2 or x[0]!=y[0]:return False
    x,y=x[-1],y[-1]
    if min(len(x),len(y))<5:return False
    if len(x)==len(y):return sum(i!=j for i,j in zip(x,y))<=1
    if abs(len(x)-len(y))!=1:return False
    if len(x)>len(y):x,y=y,x
    return any(y[:i]+y[i+1:]==x for i in range(len(y)))
