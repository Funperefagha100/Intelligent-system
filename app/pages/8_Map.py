import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402
import streamlit.components.v1 as components  # noqa: E402

from app import ui  # noqa: E402
from app.analysis import geo  # noqa: E402
from app.analysis.cdr_analysis import load_cdr  # noqa: E402

conn, user, case = ui.start("Cell-site map")
cid = case["case_id"]
st.title("Cell-site map")
st.info("A cell site shows the area a tower serves, not an exact position. Only the number that started a call or SMS has a "
        "location. Speeds between sites are rough, and a fast move can also come from data or clock errors, a shared SIM or "
        "two devices. " + ui.PROPOSAL_NOTE)

sites = geo.load_sites(conn)
if sites.empty:
    st.warning("No cell sites are loaded. A supervisor or administrator can load a cell-site file on the Upload page "
               "(Reference data: site_id, latitude, longitude, area).")
    st.stop()
cdr = load_cdr(conn, cid)
if cdr.empty or cdr["cell_site_id"].isna().all():
    st.info("This case has no call records with cell-site information.")
    st.stop()

mode = st.radio("Question", ["Where were these numbers?", "How did one number move?", "Who was in the same place?"],
                key="map_mode")
span = (cdr["time"].min().date(), cdr["time"].max().date())
dates = st.date_input("Period", value=span, min_value=span[0], max_value=span[1], key="map_dates")
start, end = (dates[0], dates[1]) if isinstance(dates, (list, tuple)) and len(dates) == 2 else (span[0], span[1])
nums = ui.pick_numbers(conn, cid, "map_num")

if mode.startswith("Where"):
    if not nums:
        st.caption("Choose or paste one or more numbers.")
        st.stop()
    summaries, rows = {}, []
    for n in nums[:8]:
        s = geo.location_summary(cdr, sites, n, start, end)
        summaries[n] = s
        area, share = geo.home_area(cdr, sites, n, start, end)
        rows.append({"number": n, "located events": int(s["events"].sum()) if len(s) else 0, "sites": len(s),
                     "most frequent area": area or "-", "share of events": f"{share:.0%}" if area else "-"})
    ui.table(rows)
    if len(nums) > 8:
        st.caption(f"The map shows the first 8 of {len(nums)} selected numbers.")
    if any(len(s) for s in summaries.values()):
        html = geo.map_locations(summaries)
        components.html(html, height=560)
        st.download_button("Download map (HTML)", html, file_name=f"{case['case_ref']}_locations.html", mime="text/html", key="dl_map")
        for n, s in summaries.items():
            with st.expander(f"Sites used by {n}"):
                ui.table(s.drop(columns=["latitude", "longitude"]))
        st.subheader("Busiest sites for the selection")
        ui.table(geo.site_hotspots(cdr, sites, nums))
    else:
        st.info("No located events for these numbers in this period.")

elif mode.startswith("How"):
    if not nums:
        st.caption("Choose or paste a number.")
        st.stop()
    num = st.selectbox("Number", nums, key="move_num")
    maxspeed = st.slider("Mark legs faster than (km/h)", 50, 900, 250, key="move_speed")
    stays = geo.stays(cdr, sites, num, start, end)
    legs = geo.movement_legs(cdr, sites, num, start, end, max_speed_kmh=maxspeed)
    c = st.columns(3)
    c[0].metric("Stops", len(stays))
    c[1].metric("Moves between sites", len(legs))
    c[2].metric("Faster than the limit", int(legs["implausible"].sum()) if len(legs) else 0)
    if len(stays) >= 1:
        html = geo.map_movement(stays, legs)
        components.html(html, height=560)
        st.caption("Red dashed lines are moves faster than the limit you chose.")
        st.download_button("Download map (HTML)", html, file_name=f"{case['case_ref']}_movement_{num}.html", mime="text/html", key="dl_move")
        st.subheader("Moves")
        ui.table(legs)
    else:
        st.info("No located events for this number in this period.")

else:
    if len(nums) < 2:
        st.caption("Choose or paste at least two numbers.")
        st.stop()
    window = st.slider("Same place within (minutes)", 5, 240, 30, key="co_window")
    meetings, summary = geo.co_locations(cdr, sites, nums, window, start, end)
    if meetings.empty:
        st.info("The selected numbers were never at the same cell site within that time window.")
    else:
        st.subheader("Pairs seen at the same site")
        ui.table(summary)
        components.html(geo.map_meetings(meetings), height=500)
        st.subheader("Meetings")
        ui.table(meetings.drop(columns=["latitude", "longitude"]))
        st.caption("Two numbers at one tower at the same time can be strangers in the same neighbourhood. "
                   "Look for repetition across different places and days.")
