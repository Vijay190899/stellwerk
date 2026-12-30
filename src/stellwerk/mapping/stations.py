"""Station map: DB EVA numbers to gtfs.de parent stations (ADR-0012 decision 1, EXP-005).

Each EVA number gets at most one GTFS parent station, by these rules (EXP-005 fixes them):

``name``
    The normalised DB name (StaDa's name, else the Timetables name) equals the normalised name
    of exactly one parent station or of its child stops. If StaDa has coordinates for the EVA,
    the parent must lie within ``NAME_MAX_M``.
``coord``
    The parent station nearest to StaDa's coordinates, if within ``COORD_MAX_M``.
``name+coord``
    Both rules pick the same parent.
``reviewed``
    An entry of the reviewed exception list (``station_exceptions.csv``), which overrides both.

Two rules that disagree leave the EVA unmapped as a ``conflict``. Nothing here reads a
timetable: EXP-005 checks the map against timetables, which the rules never see.

The exception list names GTFS stations by name and coordinates, not by ``stop_id``, because
gtfs.de's short ids are not documented as stable across feed versions.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from importlib import resources
from typing import Final

import duckdb
import numpy as np
import pyarrow as pa

from stellwerk.errors import DataContractError

# EXP-005 amendment 1 (2026-12-30, decided after EXP-005's result): live serving uses only the
# methods whose precision condition was met; name-only mappings stay in the map, not served.
SERVED_METHODS: Final = ("name+coord", "coord", "reviewed")
COORD_MAX_M: Final = 300.0
NAME_MAX_M: Final = 2000.0
EXCEPTION_MATCH_M: Final = 500.0
EARTH_RADIUS_M: Final = 6_371_000.0

_REPLACEMENTS: Final = (
    ("ä", "ae"),
    ("ö", "oe"),
    ("ü", "ue"),
    ("ß", "ss"),
)
_WORDS: Final = (
    (re.compile(r"hauptbahnhof"), "hbf"),
    (re.compile(r"bahnhof"), "bf"),
    (re.compile(r"\bsankt\b"), "st"),
    (re.compile(r"\bst\."), "st"),
    (re.compile(r"strasse\b"), "str"),
    (re.compile(r"\bstr\."), "str"),
)


def normalise(name: str | None) -> str:
    """Comparable form of a station name: case, umlauts, abbreviations and punctuation folded.

    ``"Frankfurt(Main)Hbf"``, ``"Frankfurt (Main) Hauptbahnhof"`` and ``"Frankfurt (Main), Hbf"``
    all become ``"frankfurtmainhbf"``.
    """
    if not name:
        return ""
    s = name.lower()
    for a, b in _REPLACEMENTS:
        s = s.replace(a, b)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    for pattern, repl in _WORDS:
        s = pattern.sub(repl, s)
    return re.sub(r"[^a-z0-9]", "", s)


def name_keys(name: str | None) -> list[str]:
    """Normalised name, then the same without a trailing "bf" (``"Musterdorf, Bahnhof"``)."""
    key = normalise(name)
    if not key:
        return []
    keys = [key]
    if key.endswith("bf") and not key.endswith("hbf") and len(key) > 2:
        keys.append(key[:-2])
    return keys


_MODE_PREFIX: Final = re.compile(r"^(S\+U|S|U|S-Bahn|U-Bahn)\s+")
_CITY_SUFFIX: Final = re.compile(r"^(?P<name>.+?)\s*\((?P<city>[^()]+)\)$")
_STATION_WORD: Final = re.compile(r"\b(Bhf|Bf|Bahnhof|Haltepunkt|Hp)\b\.?")
# A parenthesised qualifier is dropped, except a level: "(tief)" is a station of its own.
_QUALIFIER: Final = re.compile(r"\s*\((?!tief\)|oben\))[^()]*\)")
_SLASH_PART: Final = re.compile(r"/[^\s/]+")
_GENERIC: Final = frozenset({"hbf", "bf", "bhf", "hauptbf"})
_PLATFORM: Final = re.compile(r"^(?P<base>.+?)[\s,]+(Gl\.?|Gleis)\s*\S+$")


def name_variants(name: str | None) -> list[str]:
    """Other ways a GTFS stop name writes a DB station name, as normalised keys.

    ``"Hamburg, Reeperbahn"`` also reads ``"Reeperbahn"``; ``"S+U Warschauer Str. (Berlin)"`` also
    reads ``"Berlin Warschauer Str."``; ``"S Südkreuz Bhf (Berlin)"`` also ``"Berlin Südkreuz"``.
    Variants are tried only when the name itself matches nothing.
    """
    if not name:
        return []
    out: list[str] = []
    forms = [name]
    if ", " in name:
        forms.append(name.split(", ", 1)[1])
    for form in list(forms):
        bare = _MODE_PREFIX.sub("", form)
        m = _CITY_SUFFIX.match(bare)
        if m:
            bare = f"{m['city']} {m['name']}"
        plain = _SLASH_PART.sub("", _QUALIFIER.sub(" ", form))
        forms += [bare, _STATION_WORD.sub("", bare), plain, _STATION_WORD.sub("", plain)]
    for form in forms[1:]:
        for key in name_keys(form):
            if key not in out:
                out.append(key)
    own = set(name_keys(name))
    return [k for k in out if k not in own and k not in _GENERIC and len(k) >= 4]


def haversine_m(lat1: np.ndarray, lon1: np.ndarray, lat2: float, lon2: float) -> np.ndarray:
    """Great-circle distance in metres from each (lat1, lon1) to one point."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2) - np.radians(lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    out: np.ndarray = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(a))
    return out


@dataclass(frozen=True)
class Exception_:
    """One reviewed decision: map ``eva`` to the GTFS station of that name near that point."""

    eva: str
    decision: str  # "map" or "none"
    gtfs_name: str
    lat: float | None
    lon: float | None
    reason: str


def _exceptions_text() -> str:
    return (
        resources.files("stellwerk.mapping")
        .joinpath("station_exceptions.csv")
        .read_text(encoding="utf-8")
    )


def exceptions_digest() -> str:
    """SHA-256 of the packaged exception list, recorded with every result that uses it."""
    return "sha256:" + hashlib.sha256(_exceptions_text().encode("utf-8")).hexdigest()


def load_exceptions(text: str | None = None) -> list[Exception_]:
    """Parse the reviewed exception list (the packaged CSV unless ``text`` is given)."""
    if text is None:
        text = _exceptions_text()
    rows = list(csv.DictReader(io.StringIO(text)))
    out = []
    for r in rows:
        if r["decision"] not in {"map", "none"}:
            raise DataContractError(f"exception for {r['eva']}: decision must be map or none")
        if not r.get("reason"):
            raise DataContractError(f"exception for {r['eva']} has no reason")
        out.append(
            Exception_(
                eva=f"{int(r['eva']):08d}",
                decision=r["decision"],
                gtfs_name=r.get("gtfs_name") or "",
                lat=float(r["lat"]) if r.get("lat") else None,
                lon=float(r["lon"]) if r.get("lon") else None,
                reason=r["reason"],
            )
        )
    evas = [e.eva for e in out]
    if len(evas) != len(set(evas)):
        raise DataContractError("the exception list names an EVA number twice")
    return out


def _keys(name: str | None) -> set[str]:
    """Every key a name can match under, including its variants and its platform's station."""
    keys = set(name_keys(name)) | set(name_variants(name))
    m = _PLATFORM.match(name or "")
    if m:
        keys |= set(name_keys(m["base"])) | set(name_variants(m["base"]))
    return keys - _GENERIC


@dataclass(frozen=True)
class Parents:
    """GTFS stations: clusters of parent stations and lone stops, with every name they carry.

    The gtfs.de feeds sometimes describe one station by several top-level stops: a platform as
    its own "station" (``"Görlitz Gl. 8"`` next to ``"Görlitz Bahnhof"``), or the same station
    twice (``"Erfurt, Hauptbahnhof"`` and ``"Erfurt Hbf"``). Top-level stops within
    ``COORD_MAX_M`` of each other that share a name key form one cluster; a distinct name
    (``"Frankfurt (Main) Hauptbahnhof tief"``) keeps its own. A cluster is represented by its
    member with the most child stops (then the lowest id), and ``cluster`` maps every GTFS
    ``stop_id`` to it.
    """

    ids: list[str]
    names: list[str]
    lat: np.ndarray
    lon: np.ndarray
    by_key: dict[str, set[str]]
    by_variant: dict[str, set[str]]
    pos: dict[str, int]
    cluster: dict[str, str]

    @classmethod
    def load(cls, con: duckdb.DuckDBPyConnection) -> Parents:
        """From ``gtfs_stops`` (see :mod:`stellwerk.gtfs_tables`)."""
        stops = con.execute(
            "SELECT stop_id, stop_name, parent_id, lat, lon FROM gtfs_stops ORDER BY stop_id"
        ).fetchall()
        top = [r for r in stops if r[0] == r[2]]
        lat = np.array([r[3] for r in top], dtype=float)
        lon = np.array([r[4] for r in top], dtype=float)
        keys = [_keys(r[1]) for r in top]
        root = list(range(len(top)))

        def find(i: int) -> int:
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i

        for i in range(len(top)):
            near = np.flatnonzero(haversine_m(lat, lon, lat[i], lon[i]) <= COORD_MAX_M)
            for j in near:
                if j > i and keys[i] & keys[int(j)]:
                    root[find(int(j))] = find(i)
        children: dict[str, int] = defaultdict(int)
        for sid, _, parent, *_ in stops:
            children[parent] += sid != parent
        members: dict[int, list[int]] = defaultdict(list)
        for i in range(len(top)):
            members[find(i)].append(i)
        rep_of: dict[str, str] = {}
        keep: list[int] = []
        for group in members.values():
            rep = min(group, key=lambda i: (-children[top[i][0]], top[i][0]))
            keep.append(rep)
            for i in group:
                rep_of[top[i][0]] = top[rep][0]
        keep.sort(key=lambda i: top[i][0])
        cluster = {sid: rep_of[parent] for sid, _, parent, *_ in stops}
        by_key: dict[str, set[str]] = defaultdict(set)
        by_variant: dict[str, set[str]] = defaultdict(set)
        for sid, name, *_ in stops:
            for key in name_keys(name):
                by_key[key].add(cluster[sid])
            for key in name_variants(name):
                by_variant[key].add(cluster[sid])
        ids = [top[i][0] for i in keep]
        return cls(
            ids=ids,
            names=[top[i][1] for i in keep],
            lat=lat[keep],
            lon=lon[keep],
            by_key=dict(by_key),
            by_variant=dict(by_variant),
            pos={sid: i for i, sid in enumerate(ids)},
            cluster=cluster,
        )

    def nearest(self, lat: float, lon: float) -> tuple[str, float]:
        d = haversine_m(self.lat, self.lon, lat, lon)
        i = int(np.argmin(d))
        return self.ids[i], float(d[i])

    def name_of(self, parent: str) -> str:
        return self.names[self.pos[parent]]

    def distance(self, parent: str, lat: float, lon: float) -> float:
        i = self.pos[parent]
        return float(haversine_m(self.lat[i : i + 1], self.lon[i : i + 1], lat, lon)[0])

    def by_name(self, name: str | None) -> str | None:
        """The one station whose names match: own names first, then the variants."""
        for index in (self.by_key, self.by_variant):
            for key in name_keys(name):
                hits = index.get(key, set())
                if len(hits) == 1:
                    return next(iter(hits))
                if len(hits) > 1:
                    return None  # ambiguous: the name rule abstains
        return None


@dataclass(frozen=True)
class DbStation:
    eva: str
    stada_name: str | None
    timetable_name: str | None
    lat: float | None
    lon: float | None


MAP_SCHEMA: Final = pa.schema(
    [
        ("eva", pa.string()),
        ("gtfs_parent_stop_id", pa.string()),
        ("method", pa.string()),
        ("confidence", pa.string()),
        ("reason", pa.string()),
        ("distance_m", pa.float64()),
        ("db_name", pa.string()),
        ("gtfs_name", pa.string()),
    ]
)


def map_station(st: DbStation, parents: Parents, exc: Exception_ | None) -> dict[str, object]:
    """Apply the rules to one EVA number; ``gtfs_parent_stop_id`` is None when unmapped."""
    db_name = st.stada_name or st.timetable_name
    has_xy = st.lat is not None and st.lon is not None
    row: dict[str, object] = {
        "eva": st.eva,
        "gtfs_parent_stop_id": None,
        "method": None,
        "confidence": None,
        "reason": None,
        "distance_m": None,
        "db_name": db_name,
        "gtfs_name": None,
    }

    def found(parent: str, method: str, confidence: str) -> dict[str, object]:
        row.update(
            gtfs_parent_stop_id=parent,
            method=method,
            confidence=confidence,
            reason=None,
            gtfs_name=parents.name_of(parent),
            distance_m=round(parents.distance(parent, st.lat, st.lon), 1)  # type: ignore[arg-type]
            if has_xy
            else None,
        )
        return row

    if exc is not None:
        if exc.decision == "none":
            row.update(method="reviewed", reason=f"reviewed: no GTFS station ({exc.reason})")
            return row
        parent = resolve_exception(exc, parents)
        if parent is None:
            row.update(reason=f"reviewed entry not found in this feed: {exc.gtfs_name}")
            return row
        return found(parent, "reviewed", "high")

    by_name = parents.by_name(st.stada_name) or parents.by_name(st.timetable_name)
    by_coord = None
    if st.lat is not None and st.lon is not None:
        nearest, dist = parents.nearest(st.lat, st.lon)
        by_coord = nearest if dist <= COORD_MAX_M else None
        if by_name is not None and parents.distance(by_name, st.lat, st.lon) > NAME_MAX_M:
            row["reason"] = "name match too far away"
            by_name = None
            if by_coord is None:
                return row
    if by_name is not None and by_coord is not None:
        if by_name == by_coord:
            return found(by_name, "name+coord", "high")
        row["reason"] = "conflict: name and coordinates pick different stations"
        return row
    if by_name is not None:
        return found(by_name, "name", "medium")
    if by_coord is not None:
        return found(by_coord, "coord", "medium")
    row["reason"] = row["reason"] or ("no candidate" if has_xy else "no candidate, no coordinates")
    return row


def resolve_exception(exc: Exception_, parents: Parents) -> str | None:
    """The parent station named in a reviewed entry: same name, nearest to its point."""
    idx = [i for i, n in enumerate(parents.names) if n == exc.gtfs_name]
    if not idx:
        return None
    if exc.lat is None or exc.lon is None:
        return parents.ids[idx[0]] if len(idx) == 1 else None
    d = haversine_m(parents.lat[idx], parents.lon[idx], exc.lat, exc.lon)
    j = int(np.argmin(d))
    return parents.ids[idx[j]] if d[j] <= EXCEPTION_MATCH_M else None


def build(stations: list[DbStation], parents: Parents, exceptions: list[Exception_]) -> pa.Table:
    """The station map: one row per EVA number, mapped or with the reason it is not."""
    by_eva = {e.eva: e for e in exceptions}
    ordered = sorted(stations, key=lambda s: s.eva)
    rows = [map_station(st, parents, by_eva.get(st.eva)) for st in ordered]
    return pa.Table.from_pylist(rows, schema=MAP_SCHEMA)


def map_digest(table: pa.Table) -> str:
    """SHA-256 of the map's content (sorted CSV), recorded to show the map was frozen."""
    ordered = table.sort_by("eva")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(ordered.column_names)
    for row in ordered.to_pylist():
        writer.writerow(["" if v is None else v for v in row.values()])
    return "sha256:" + hashlib.sha256(buf.getvalue().encode("utf-8")).hexdigest()


def load_db_stations(
    con: duckdb.DuckDBPyConnection, processed_files: list[str], stada_file: str
) -> tuple[list[DbStation], dict[str, int]]:
    """EVA numbers of the history with their names and StaDa coordinates, and stops per EVA."""
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE db_volume AS
        SELECT eva, count(*) AS stops, min(station_name) AS timetable_name
        FROM read_parquet({processed_files!r}) GROUP BY eva
        """
    )
    rows = con.execute(
        f"""
        SELECT v.eva, s.name, v.timetable_name, s.lat, s.lon, v.stops
        FROM db_volume v LEFT JOIN read_parquet('{stada_file}') s USING (eva)
        ORDER BY v.eva
        """
    ).fetchall()
    stations = [DbStation(r[0], r[1], r[2], r[3], r[4]) for r in rows]
    return stations, {r[0]: int(r[5]) for r in rows}


def with_served(table: pa.Table) -> pa.Table:
    """The map plus a ``served`` flag: mapped by a method in ``SERVED_METHODS``."""
    served = [
        r["gtfs_parent_stop_id"] is not None and r["method"] in SERVED_METHODS
        for r in table.select(["gtfs_parent_stop_id", "method"]).to_pylist()
    ]
    return table.append_column("served", pa.array(served, pa.bool_()))


def reverse(table: pa.Table, volume: dict[str, int], parents: Parents) -> pa.Table:
    """``(gtfs_parent_stop_id, station)`` for every GTFS stop of a mapped station.

    Several EVA numbers can share one GTFS station (Berlin Hbf has a main-level and an
    underground EVA but one GTFS station); the EVA with most 2026-11 stops is used, then the
    lowest number. Every stop of the station's cluster gets it, so the GTFS-RT adapter, which
    looks up a stop's ``parent_id``, finds it whichever member stop a train uses. Rows with
    ``served = false`` are left out.
    """
    best: dict[str, str] = {}
    for r in table.to_pylist():
        cluster = r["gtfs_parent_stop_id"]
        if cluster is None or not r.get("served", True):
            continue
        current = best.get(cluster)
        rank = (-volume.get(r["eva"], 0), r["eva"])
        if current is None or rank < (-volume.get(current, 0), current):
            best[cluster] = r["eva"]
    stops = sorted(s for s, c in parents.cluster.items() if c in best)
    return pa.table(
        {
            "gtfs_parent_stop_id": pa.array(stops, pa.string()),
            "station": pa.array([best[parents.cluster[s]] for s in stops], pa.string()),
        }
    )


def clusters(parents: Parents) -> pa.Table:
    """``(stop_id, cluster)`` for every GTFS stop."""
    stops = sorted(parents.cluster)
    return pa.table(
        {
            "stop_id": pa.array(stops, pa.string()),
            "cluster": pa.array([parents.cluster[s] for s in stops], pa.string()),
        }
    )
