"""Map raw train labels to the six evaluation categories (ICE, IC, EC, RE, RB, S) plus ``other``.

The same mapping is applied to GTFS ``route_short_name`` values (``"RE2"``, ``"ICE 23"``) and to
DB Timetables ``train_type`` values (``"ICE"``, ``"MEX"``), so live and historical data share one
slice definition (docs/EVAL_PROTOCOL.md, section "Slices"). For DB data, private operators put
their brand into ``train_type`` (``"HLB"``, ``"NX"``); staging then falls back to the line number
(``"RB90"``), see ``stellwerk.history.tables`` and FAIL-014.
"""

from __future__ import annotations

import re
from typing import Final

CATEGORIES: Final = ("ICE", "IC", "EC", "RE", "RB", "S", "other")

_PREFIX: Final = re.compile(r"^\s*([A-Za-zÄÖÜäöü]+)")
_MAP: Final[dict[str, str]] = {
    "ICE": "ICE",
    "IC": "IC",
    "ICD": "IC",
    "EC": "EC",
    "ECE": "EC",
    "RE": "RE",
    "IRE": "RE",
    "MEX": "RE",  # Metropolexpress (Baden-Wuerttemberg), operated as a regional express
    "FEX": "RE",  # Flughafen-Express (Berlin), regional express product
    "RB": "RB",
    "S": "S",
    "RS": "S",  # Regio-S-Bahn (Bremen/Lower Saxony)
}


def train_category(label: str | None) -> str:
    """Return the evaluation category for a raw label such as ``"RE2"`` or ``"ICE"``."""
    if not label:
        return "other"
    match = _PREFIX.match(label)
    if match is None:
        return "other"
    return _MAP.get(match.group(1).upper(), "other")
