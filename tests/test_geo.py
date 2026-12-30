import pandas as pd
import pytest

from app.analysis import geo
from app.analysis.cdr_analysis import load_cdr
from app.core.db import connect

SITES = pd.DataFrame([
    {"site_id": "LAG-01", "latitude": 6.5244, "longitude": 3.3792, "area": "Lagos"},
    {"site_id": "LAG-02", "latitude": 6.53, "longitude": 3.39, "area": "Lagos"},
    {"site_id": "ABU-01", "latitude": 9.0765, "longitude": 7.3986, "area": "Abuja"},
    {"site_id": "KAN-01", "latitude": 12.0022, "longitude": 8.5920, "area": "Kano"},
])
A, B, C = "2348031111111", "2348032222222", "2348033333333"


def cdr(rows):
    df = pd.DataFrame(rows, columns=["a_number", "b_number", "start_time", "cell_site_id"])
    df["time"] = pd.to_datetime(df["start_time"])
    return df


def test_haversine_known_distance():
    d = float(geo.haversine_km(6.5244, 3.3792, 9.0765, 7.3986))          # Lagos to Abuja is about 536 km by air
    assert 520 < d < 550
    assert float(geo.haversine_km(6.5, 3.4, 6.5, 3.4)) == 0


def test_location_summary_home_area_and_only_a_party_is_located():
    d = cdr([(A, B, "2026-10-01 09:00:00", "LAG-01"), (A, B, "2026-10-01 10:00:00", "LAG-01"),
             (A, B, "2026-10-02 10:00:00", "LAG-02"), (A, B, "2026-10-03 10:00:00", "ABU-01"),
             (B, A, "2026-10-04 10:00:00", "KAN-01")])                          # B started this one, so it locates B, not A
    s = geo.location_summary(d, SITES, A)
    assert list(s["site_id"]) == ["LAG-01", "LAG-02", "ABU-01"] and list(s["events"]) == [2, 1, 1]
    assert abs(s["share"].sum() - 1) < 0.01
    assert geo.home_area(d, SITES, A) == ("Lagos", 0.75)
    assert geo.home_area(d, SITES, "unknown") == (None, 0.0)
    assert geo.location_summary(d, SITES, A, start="2026-10-02", end="2026-10-02")["events"].sum() == 1   # date filter


def test_stays_merge_consecutive_events_at_one_site():
    d = cdr([(A, B, "2026-10-01 09:00:00", "LAG-01"), (A, B, "2026-10-01 09:30:00", "LAG-01"),
             (A, B, "2026-10-01 14:00:00", "ABU-01"), (A, B, "2026-10-01 15:00:00", "LAG-01")])
    st = geo.stays(d, SITES, A)
    assert list(st["site_id"]) == ["LAG-01", "ABU-01", "LAG-01"] and list(st["events"]) == [2, 1, 1]


def test_movement_legs_speed_and_implausible_flag():
    d = cdr([(A, B, "2026-10-01 09:00:00", "LAG-01"),
             (A, B, "2026-10-01 14:30:00", "ABU-01"),      # about 536 km in 5.5 h: about 97 km/h, plausible
             (A, B, "2026-10-01 14:40:00", "KAN-01")])     # about 400 km in 10 min: implausible
    legs = geo.movement_legs(d, SITES, A)
    assert len(legs) == 2 and list(legs["from_area"]) == ["Lagos", "Abuja"]
    assert 80 < legs.loc[0, "speed_kmh"] < 120 and not legs.loc[0, "implausible"]
    assert legs.loc[1, "implausible"] and legs.loc[1, "speed_kmh"] > 1000
    assert not geo.movement_legs(d, SITES, A, max_speed_kmh=5000)["implausible"].any()
    assert geo.movement_legs(d, SITES, "unknown").empty


def test_same_instant_at_two_far_sites_is_marked_implausible():
    d = cdr([(A, B, "2026-10-01 09:00:00", "LAG-01"), (A, B, "2026-10-01 09:00:00", "KAN-01")])
    legs = geo.movement_legs(d, SITES, A)
    assert len(legs) == 1 and legs.loc[0, "implausible"]


def test_co_locations_window_and_meeting_merge():
    d = cdr([(A, C, "2026-10-01 09:00:00", "LAG-01"), (B, C, "2026-10-01 09:10:00", "LAG-01"),     # together
             (A, C, "2026-10-01 09:20:00", "LAG-01"), (B, C, "2026-10-01 09:25:00", "LAG-01"),     # same meeting, merged
             (A, C, "2026-10-02 09:00:00", "ABU-01"), (B, C, "2026-10-02 12:00:00", "ABU-01"),     # 3 h apart: not together
             (A, C, "2026-10-03 09:00:00", "KAN-01"), (B, C, "2026-10-03 09:05:00", "LAG-01")])    # near in time, different sites
    meetings, summary = geo.co_locations(d, SITES, [A, B], window_min=30)
    assert len(meetings) == 1 and meetings.loc[0, "site_id"] == "LAG-01" and meetings.loc[0, "pairs"] >= 2
    assert (meetings.loc[0, "number_a"], meetings.loc[0, "number_b"]) == (A, B) and summary.loc[0, "meetings"] == 1
    wide, _ = geo.co_locations(d, SITES, [A, B], window_min=240)
    assert set(wide["site_id"]) == {"LAG-01", "ABU-01"}
    none, s2 = geo.co_locations(d, SITES, [A, C], window_min=30)
    assert none.empty and s2.empty


def test_hotspots_and_maps_render():
    d = cdr([(A, B, "2026-10-01 09:00:00", "LAG-01"), (C, B, "2026-10-01 09:05:00", "LAG-01"),
             (A, B, "2026-10-02 09:00:00", "ABU-01")])
    h = geo.site_hotspots(d, SITES)
    assert h.loc[0, "site_id"] == "LAG-01" and h.loc[0, "events"] == 2 and h.loc[0, "numbers"] == 2
    html = geo.map_locations({A: geo.location_summary(d, SITES, A)})
    assert "<html" in html.lower() and "LAG-01" in html
    legs = geo.movement_legs(d, SITES, A)
    assert "stop 1" in geo.map_movement(geo.stays(d, SITES, A), legs)
    m, _ = geo.co_locations(d, SITES, [A, C], 30)
    assert "meeting" in geo.map_meetings(m)


def test_on_the_demo_case_home_areas_match_the_cell_sites(env):
    conn = connect()
    cid = conn.execute("SELECT case_id FROM cases WHERE case_ref='DEMO-001'").fetchone()[0]
    cd, sites = load_cdr(conn, cid), geo.load_sites(conn)
    assert len(sites) == 48
    busy = cd.dropna(subset=["cell_site_id"]).groupby("a_number").size().sort_values(ascending=False).index[0]
    area, share = geo.home_area(cd, sites, busy)
    assert area in set(sites["area"]) and 0 < share <= 1
