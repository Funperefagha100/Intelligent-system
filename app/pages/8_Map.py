import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402

ui.start("Cell-site map")
st.title("Cell-site map")
st.info("Planned for Phase 2: map of cell-site locations and movement for selected numbers.")