"""Шим совместимости: база городов переехала в botyaracities.shared.cities_db."""
from botyaracities.shared.cities_db import (  # noqa: F401
    CITIES_BY_LETTER,
    CITIES_SET,
    FORBIDDEN_LETTERS,
    RUSSIAN_CITIES,
    get_required_letter,
    normalize,
)
