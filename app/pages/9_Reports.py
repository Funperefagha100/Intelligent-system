import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st  # noqa: E402

from app import ui  # noqa: E402

ui.start("Reports")
st.title("Reports")
st.info("Planned: a PDF report of the case summary, selected entities, flags with explanations and the graph.")