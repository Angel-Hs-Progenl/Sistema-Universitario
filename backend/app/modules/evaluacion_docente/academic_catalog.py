"""Identidad de programas académicos, sin modificar registros históricos."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_catalog():
    path = Path(__file__).resolve().parents[4] / 'shared' / 'academic-catalog.json'
    return json.loads(path.read_text(encoding='utf-8'))


def normalize(value):
    value = unicodedata.normalize('NFKD', value.casefold())
    return ' '.join(''.join(c for c in value if not unicodedata.combining(c)).split())


def program_label(program):
    return f"{program['level']} - {program['name']} ({program['code']})"


def candidates(career, quarter):
    key = normalize(career)
    catalog = load_catalog()
    exact = [p for p in catalog if key in (normalize(p['code']), normalize(program_label(p)))]
    if exact:
        return exact
    matches = [p for p in catalog if normalize(p['name']) == key]
    if len(matches) > 1:
        # Prefer evidence in the supplied catalog; missing terms do not prove absence.
        by_level = [p for p in matches if (p['level'] == 'TSU' and quarter <= 6)
                    or (p['level'] == 'ING' and quarter >= 7)]
        if by_level and all(p['level'] in ('TSU', 'ING') for p in matches):
            return by_level
    return matches


def same_program(left, right, quarter):
    if normalize(left) == normalize(right):
        return True
    return bool({p['code'] for p in candidates(left, quarter)} &
                {p['code'] for p in candidates(right, quarter)})


def explicit_program(career):
    key = normalize(career)
    return next((p for p in load_catalog() if key in
                 (normalize(program_label(p)), normalize(p['code']))), None)
