"""Local browser UI for the full finance-agent LangGraph pipeline.

Run from the repository root with:

    streamlit run demos/streamlit_app.py
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


EXAMPLE_QUESTION = (
    "Compare KO and PEP on annual revenue, net margin, one-year return, "
    "volatility, and Sharpe ratio."
)

AGENT_LABELS = {
    "fundamental": "Fundamental",
    "macro": "Macro",
    "quant": "Quant",
}


def _set_question(question: str) -> None:
    st.session_state["question_editor"] = question
    st.session_state.pop("last_state", None)
    st.session_state.pop("last_question", None)


@st.cache_resource(show_spinner=False)
def _pipeline():
    # Import lazily so Streamlit can render setup guidance before graph initialization.
    from agent.graph.graph import build_graph

    return build_graph()


@st.cache_resource(show_spinner=False)
def _data_panel(run_date: str) -> dict:
    """Refresh and archive the shared panel once per calendar date, not per question."""
    from demos.data_panel import refresh_data_panel

    return refresh_data_panel(run_date)


def _model_ready() -> bool:
    # The shared model loader reads the repository's ignored .env file without
    # exposing the key in the UI or logs.
    from agent.loop import _load_env

    _load_env()
    return bool(os.environ.get("OPENAI_API_KEY", "").strip())


def _show_citations(citations: list[dict]) -> None:
    if not citations:
        st.caption("No citations were returned for this answer.")
        return

    for citation in citations:
        if not isinstance(citation, dict):
            continue
        source = citation.get("source") or "Source"
        ticker = citation.get("ticker")
        concept = citation.get("concept")
        event_date = citation.get("date") or citation.get("period_end")
        source_id = citation.get("id")
        details = [str(part) for part in (ticker, concept, event_date, source_id) if part]
        st.markdown(_markdown_text(f"- **{source}:** " + " · ".join(details)))


def _markdown_text(text: str) -> str:
    """Keep currency symbols literal so Streamlit doesn't parse them as inline math."""
    return re.sub(r"(?<!\\)\$", r"\\$", str(text))


def _show_result(state: dict, submitted_question: str) -> None:
    answer = (state.get("answer") or state.get("reply") or "No answer was returned.").strip()
    results = state.get("results") or {}
    agent_names = [AGENT_LABELS.get(name, name) for name in results if name in AGENT_LABELS]

    with st.container(border=True):
        st.subheader("Answer", anchor=False)
        st.caption(f"For: {submitted_question}")
        st.markdown(_markdown_text(answer))
        badges = []
        if agent_names:
            badges.extend(("Agent · " + name, "blue") for name in agent_names)
        if badges:
            with st.container(horizontal=True, vertical_alignment="center", gap="small", wrap=True):
                for label, color in badges:
                    st.badge(label, color=color)

    # Keep state["validation"] intact for traces and evaluation; the chat view
    # intentionally shows only the checked answer and its source references.

    citations = state.get("citations") or []
    if citations:
        with st.expander("Sources and dates", expanded=False):
            _show_citations(citations)

    if results:
        with st.expander("Specialist outputs"):
            for name, result in results.items():
                if name not in AGENT_LABELS or not isinstance(result, dict):
                    continue
                st.markdown(f"**{AGENT_LABELS[name]}**")
                text = result.get("text")
                if text:
                    st.markdown(_markdown_text(str(text)))
                gaps = result.get("gaps") or []
                if gaps:
                    st.caption("Reported gaps: " + ", ".join(
                        f"{gap.get('kind', 'gap')}: {gap.get('name', 'unspecified')}"
                        for gap in gaps
                        if isinstance(gap, dict)
                    ))


def main() -> None:
    st.set_page_config(
        page_title="Portfolio Agent Demo",
        page_icon=":material/insights:",
        layout="wide",
    )
    with st.container(border=True):
        title_col, roles_col = st.columns([1.1, 1], vertical_alignment="center")
        with title_col:
            st.header("Portfolio Agent", anchor=False)
            st.caption("Company, market, and macro research in one view.")
        with roles_col:
            with st.container(horizontal=True, vertical_alignment="center", gap="small", wrap=True):
                for agent in ("Coordinator", "Fundamental", "Macro", "Quant", "Validator"):
                    st.badge(agent, color="blue")

    panel_date = date.today().isoformat()
    with st.spinner("Refreshing the shared data panel…"):
        panel = _data_panel(panel_date)
    quant_panel = panel.get("quant") or {}
    macro_panel = panel.get("macro") or {}
    freshness = []
    if quant_panel.get("last_price_date"):
        freshness.append(f"prices through {quant_panel['last_price_date']}")
    if macro_panel.get("last_observation_date"):
        freshness.append(f"macro observations through {macro_panel['last_observation_date']}")
    archive = panel.get("database") or {}
    if "question_editor" not in st.session_state:
        st.session_state["question_editor"] = (
            st.session_state.get("question") or ""
        )

    input_col, result_col = st.columns([0.92, 1.25], gap="large")
    with input_col:
        for warning in panel.get("warnings", []):
            st.warning(warning)
        if panel.get("warnings") and st.button("Retry data refresh", key="retry_data_panel"):
            _data_panel.clear()
            st.rerun()
        if freshness:
            with st.container(border=True):
                with st.container(horizontal=True, vertical_alignment="center", gap="small", wrap=True):
                    for item in freshness:
                        label = "Prices · " if item.startswith("prices") else "Macro · "
                        st.badge(label + item.split(" through ", 1)[-1], color="green", icon=":material/check_circle:")
                st.caption(f"Data refreshed {panel.get('run_date', panel_date)}")
        with st.expander("Data details", expanded=False):
            if macro_panel.get("no_new_vintages"):
                st.caption(
                    "FRED checked through "
                    f"{macro_panel.get('checked_through', panel_date)} · no new or revised values"
                )
            if archive:
                st.caption(
                    "Append-only archive · "
                    f"{archive.get('quant_records', 0):,} price versions · "
                    f"{archive.get('macro_records', 0):,} macro versions"
                )

        with st.container(border=True):
            st.subheader("Your question", anchor=False)
            st.caption("Ask about a company, market performance, or interest-rate scenario.")
            with st.form("analysis_form", clear_on_submit=False, border=False):
                question = st.text_area(
                    "Question",
                    key="question_editor",
                    height=110,
                    label_visibility="collapsed",
                    placeholder="Type a finance question…",
                )
                left, right = st.columns([1, 1], vertical_alignment="bottom")
                with left:
                    as_of = st.date_input(
                        "Data as of",
                        value=date.today(),
                        key="as_of",
                        min_value=date(2000, 1, 1),
                        max_value=date.today(),
                        help="The agents use this date as the point-in-time cutoff where supported.",
                    )
                with right:
                    run = st.form_submit_button(
                        "Run analysis", type="primary", icon=":material/arrow_forward:", width="stretch"
                    )
        st.caption("For example")
        st.button(
            EXAMPLE_QUESTION,
            key="suggested_question",
            width="stretch",
            on_click=_set_question,
            args=(EXAMPLE_QUESTION,),
            icon=":material/auto_awesome:",
        )

        if run:
            st.session_state.pop("last_state", None)
            st.session_state.pop("last_question", None)
            # Form submission sends the question and as-of date together, so these
            # values are the exact prompt and cutoff the user submitted.
            submitted_question = str(question).strip()
            if not submitted_question:
                st.warning("Enter a question first.")
            elif not _model_ready():
                st.error(
                    "The live agent pipeline needs an OpenAI API key. Add a valid "
                    "OPENAI_API_KEY to the repository's .env file, then click Run analysis again."
                )
            else:
                try:
                    with st.spinner("Coordinator and agents are working…"):
                        state = _pipeline().invoke(
                            {
                                "question": submitted_question,
                                "as_of": as_of.isoformat(),
                                "revisions": 0,
                                "feedback": [],
                            }
                        )
                    graph_question = str(state.get("question") or "").strip()
                    if graph_question != submitted_question:
                        raise RuntimeError(
                            "The pipeline returned a result for a different question. "
                            "No answer was displayed; please run the question again."
                        )
                    st.session_state["last_state"] = state
                    st.session_state["last_question"] = submitted_question
                except Exception as error:
                    st.error(f"The pipeline could not complete this request: {error}")

    last_state = st.session_state.get("last_state")
    last_question = st.session_state.get("last_question")
    # On a form submit, Streamlit's returned widget value can be newer than the
    # session_state copy for that rerun. Compare with the returned value so the
    # just-completed answer is shown for exactly the submitted prompt.
    current_question = str(question).strip()
    with result_col:
        if last_state and last_question == current_question:
            _show_result(last_state, last_question)
        elif last_state and current_question:
            st.info("The question has changed since the last run. Click Run analysis to refresh the answer.")
        else:
            with st.container(border=True):
                st.subheader("Your answer", anchor=False)
                st.caption("Your coordinated findings will appear here after you run an analysis.")
        st.caption("Explore routing and node-level traces in the separate LangGraph demo.")


if __name__ == "__main__":
    main()
