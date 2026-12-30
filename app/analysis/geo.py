"""
Cell-site analysis: where a number was used, how it moved, and who was in the same place.

Only the A-party (the subscriber whose record it is) has a cell site in a CDR row, so a number's
locations come from the events it started. A cell site shows the AREA a tower serves, not a precise
position, and speed estimates between sites are rough. Fast legs can mean travel, but also data or
clock errors, a shared SIM, or two devices; they are shown for the investigator to judge, never as findings.
"""
from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd

EARTH_KM = 6371.0088
PALETTE = ["#4e79a7", "#e15759", "#59a14f", "#f28e2b", "#b07aa1", "#76b7b2", "#edc948", "#9c755f"]


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def load_sites(conn) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT site_id, latitude, longitude, area FROM cell_sites", conn)
    return df


def located_events(cdr: pd.DataFrame, sites: pd.DataFrame, numbers=None) -> pd.DataFrame:
    """Events started by the number(s) that carry a known cell site, with coordinates."""
    ev = cdr.dropna(subset=["cell_site_id"]).rename(columns={"a_number": "number"})
    if numbers is not None:
        ev = ev[ev["number"].isin(numbers)]
    ev = ev.merge(sites, left_on="cell_site_id", right_on="site_id", how="inner")
    return ev[["number", "time", "site_id", "area", "latitude", "longitude"]].sort_values(["number", "time"]).reset_index(drop=True)


def _in_range(ev: pd.DataFrame, start=None, end=None) -> pd.DataFrame:
    if start is not None:
        ev = ev[ev["time"] >= pd.Timestamp(start)]
    if end is not None:
        ev = ev[ev["time"] < pd.Timestamp(end) + pd.Timedelta(days=1)]
    return ev


def location_summary(cdr, sites, msisdn, start=None, end=None) -> pd.DataFrame:
    ev = _in_range(located_events(cdr, sites, [msisdn]), start, end)
    if ev.empty:
        return pd.DataFrame(columns=["site_id", "area", "events", "share", "first", "last", "latitude", "longitude"])
    g = ev.groupby(["site_id", "area", "latitude", "longitude"]).agg(events=("time", "size"), first=("time", "min"),
                                                                      last=("time", "max")).reset_index()
    g["share"] = (g["events"] / g["events"].sum()).round(3)
    g = g.sort_values(["events", "first"], ascending=[False, True])      # ties: earliest first, so order is stable
    return g[["site_id", "area", "events", "share", "first", "last", "latitude", "longitude"]].reset_index(drop=True)


def home_area(cdr, sites, msisdn, start=None, end=None):
    """The area where most of the number's located events happened: (area, share) or (None, 0.0)."""
    ev = _in_range(located_events(cdr, sites, [msisdn]), start, end)
    if ev.empty:
        return None, 0.0
    c = ev["area"].value_counts()
    return c.index[0], round(float(c.iloc[0] / c.sum()), 3)


def site_hotspots(cdr, sites, numbers=None, n: int = 15) -> pd.DataFrame:
    ev = located_events(cdr, sites, numbers)
    if ev.empty:
        return pd.DataFrame(columns=["site_id", "area", "events", "numbers"])
    g = ev.groupby(["site_id", "area"]).agg(events=("time", "size"), numbers=("number", "nunique")).reset_index()
    return g.sort_values("events", ascending=False).head(n).reset_index(drop=True)


def stays(cdr, sites, msisdn, start=None, end=None) -> pd.DataFrame:
    """Consecutive events at the same cell site are merged into one stay."""
    ev = _in_range(located_events(cdr, sites, [msisdn]), start, end).reset_index(drop=True)
    if ev.empty:
        return pd.DataFrame(columns=["site_id", "area", "latitude", "longitude", "arrived", "left", "events"])
    ev["block"] = (ev["site_id"] != ev["site_id"].shift()).cumsum()
    return (ev.groupby("block").agg(site_id=("site_id", "first"), area=("area", "first"), latitude=("latitude", "first"),
                                    longitude=("longitude", "first"), arrived=("time", "min"), left=("time", "max"),
                                    events=("time", "size")).reset_index(drop=True))


def movement_legs(cdr, sites, msisdn, start=None, end=None, max_speed_kmh: float = 250.0, min_leg_km: float = 1.0) -> pd.DataFrame:
    """Moves between consecutive stays at different sites. `implausible` marks legs faster than max_speed_kmh."""
    cols = ["leg", "depart", "arrive", "from_area", "to_area", "from_site", "to_site", "km", "minutes", "speed_kmh", "implausible"]
    st = stays(cdr, sites, msisdn, start, end)
    if len(st) < 2:
        return pd.DataFrame(columns=cols)
    a, b = st.iloc[:-1].reset_index(drop=True), st.iloc[1:].reset_index(drop=True)
    km = haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    minutes = (b["arrived"] - a["left"]).dt.total_seconds() / 60
    with np.errstate(divide="ignore", invalid="ignore"):
        speed = np.where(minutes > 0, km / (minutes / 60), np.inf)
    out = pd.DataFrame({"leg": range(1, len(a) + 1), "depart": a["left"], "arrive": b["arrived"], "from_area": a["area"],
                        "to_area": b["area"], "from_site": a["site_id"], "to_site": b["site_id"], "km": np.round(km, 1),
                        "minutes": np.round(minutes, 1), "speed_kmh": np.round(speed, 0)})
    out["implausible"] = (out["km"] >= min_leg_km) & (out["speed_kmh"] > max_speed_kmh)
    return out[cols]


def co_locations(cdr, sites, numbers, window_min: float = 30, start=None, end=None):
    """Times when two selected numbers were at the same cell site within window_min minutes.
    Returns (meetings, pair_summary); one meeting merges all matching event pairs close in time."""
    ev = _in_range(located_events(cdr, sites, numbers), start, end)
    rows = []
    for na, nb in combinations(sorted(set(numbers)), 2):
        m = ev[ev["number"] == na].merge(ev[ev["number"] == nb], on="site_id", suffixes=("_a", "_b"))
        m = m[(m["time_a"] - m["time_b"]).abs() <= pd.Timedelta(minutes=window_min)]
        if m.empty:
            continue
        m = m.assign(t0=m[["time_a", "time_b"]].min(axis=1), t1=m[["time_a", "time_b"]].max(axis=1)).sort_values(["site_id", "t0"])
        for site, g in m.groupby("site_id"):
            cur = None
            for r in g.itertuples():
                if cur and (r.t0 - cur["end"]) <= pd.Timedelta(minutes=window_min):
                    cur["end"] = max(cur["end"], r.t1)
                    cur["pairs"] += 1
                else:
                    if cur:
                        rows.append(cur)
                    cur = {"number_a": na, "number_b": nb, "site_id": site, "area": r.area_a, "latitude": r.latitude_a,
                           "longitude": r.longitude_a, "start": r.t0, "end": r.t1, "pairs": 1}
            rows.append(cur)
    cols = ["number_a", "number_b", "site_id", "area", "start", "end", "pairs", "latitude", "longitude"]
    meetings = pd.DataFrame(rows, columns=cols).sort_values("start").reset_index(drop=True) if rows else pd.DataFrame(columns=cols)
    if meetings.empty:
        return meetings, pd.DataFrame(columns=["number_a", "number_b", "meetings", "sites", "first", "last"])
    summary = (meetings.groupby(["number_a", "number_b"]).agg(meetings=("start", "size"), sites=("site_id", "nunique"),
                                                              first=("start", "min"), last=("end", "max"))
               .reset_index().sort_values("meetings", ascending=False).reset_index(drop=True))
    return meetings, summary


# ------------------------------------------------------------------ maps (folium -> self-contained HTML)
def _base_map(lat, lon, bounds):
    import folium
    m = folium.Map(location=[float(np.mean(lat)), float(np.mean(lon))], zoom_start=6, tiles="OpenStreetMap", control_scale=True)
    if bounds:
        m.fit_bounds(bounds)
    return m


def _bounds(df):
    return [[float(df["latitude"].min()) - .2, float(df["longitude"].min()) - .2],
            [float(df["latitude"].max()) + .2, float(df["longitude"].max()) + .2]]


def map_locations(summaries: dict) -> str:
    """One coloured circle per site per number; radius grows with the number of events."""
    import folium
    allp = pd.concat([s.assign(number=n) for n, s in summaries.items() if len(s)], ignore_index=True)
    m = _base_map(allp["latitude"], allp["longitude"], _bounds(allp))
    for i, (num, s) in enumerate(summaries.items()):
        col = PALETTE[i % len(PALETTE)]
        for r in s.itertuples():
            folium.CircleMarker([r.latitude, r.longitude], radius=5 + min(25, r.events ** 0.5 * 2), color=col, fill=True,
                                fill_opacity=0.45, weight=1.5,
                                tooltip=f"{num}: {r.events} events at {r.site_id} ({r.area})",
                                popup=f"{num}<br>{r.site_id}, {r.area}<br>{r.events} events ({r.share:.0%})<br>"
                                      f"{str(r.first)[:16]} to {str(r.last)[:16]}").add_to(m)
    return m.get_root().render()


def map_movement(st: pd.DataFrame, legs: pd.DataFrame, color: str = "#1f77b4") -> str:
    import folium
    m = _base_map(st["latitude"], st["longitude"], _bounds(st))
    folium.PolyLine(st[["latitude", "longitude"]].values.tolist(), color=color, weight=2.5, opacity=0.7).add_to(m)
    bad = set(legs.loc[legs["implausible"], "leg"]) if len(legs) else set()
    for i, r in enumerate(st.itertuples(), 1):
        folium.CircleMarker([r.latitude, r.longitude], radius=5, color=color, fill=True, fill_opacity=0.9,
                            tooltip=f"stop {i}: {r.site_id} ({r.area})",
                            popup=f"stop {i}: {r.site_id}, {r.area}<br>{str(r.arrived)[:16]} to {str(r.left)[:16]}<br>{r.events} events").add_to(m)
    for r in (legs[legs["implausible"]].itertuples() if len(legs) else []):
        s, e = st.iloc[r.leg - 1], st.iloc[r.leg]
        folium.PolyLine([[s["latitude"], s["longitude"]], [e["latitude"], e["longitude"]]], color="#d32f2f", weight=3,
                        dash_array="6", tooltip=f"{r.km} km in {r.minutes} min ({r.speed_kmh:.0f} km/h)").add_to(m)
    return m.get_root().render()


def map_meetings(meetings: pd.DataFrame) -> str:
    import folium
    g = meetings.groupby(["site_id", "area", "latitude", "longitude"]).agg(n=("start", "size")).reset_index()
    m = _base_map(g["latitude"], g["longitude"], _bounds(g))
    for r in g.itertuples():
        folium.CircleMarker([r.latitude, r.longitude], radius=6 + min(20, r.n * 2), color="#6a1b9a", fill=True, fill_opacity=0.5,
                            tooltip=f"{r.site_id} ({r.area}): {r.n} meeting(s)").add_to(m)
    return m.get_root().render()
