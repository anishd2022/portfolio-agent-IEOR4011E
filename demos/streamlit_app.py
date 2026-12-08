"""Local browser UI for the full finance-agent LangGraph pipeline.

Run from the repository root with:

    streamlit run demos/streamlit_app.py
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


EXAMPLES = {
    "Company analysis": (
        "Ask a finance question about [company/ticker]."
    ),
}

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
        st.markdown(f"- **{source}:** " + " · ".join(details))


def _show_result(state: dict, submitted_question: str) -> None:
    answer = (state.get("answer") or state.get("reply") or "No answer was returned.").strip()
    results = state.get("results") or {}
    agent_names = [AGENT_LABELS.get(name, name) for name in results if name in AGENT_LABELS]
    report = state.get("validation") or {}

    st.markdown("### Answer")
    st.caption(f"For: {submitted_question}")
    st.markdown(answer)

    if agent_names:
        st.caption("Agents called: " + " · ".join(agent_names))

    verdict = report.get("verdict")
    if verdict:
        if verdict == "pass":
            st.success("Validation: passed")
        elif verdict == "revise":
            st.info("Validation requested a revision")
        else:
            st.warning(f"Validation: {verdict}")

    notes = report.get("notes") or []
    if notes:
        with st.expander("Limitations / follow-up notes"):
            for note in notes:
                st.markdown(f"- {note}")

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
                    st.write(text)
                gaps = result.get("gaps") or []
                if gaps:
                    st.caption("Reported gaps: " + ", ".join(
                        f"{gap.get('kind', 'gap')}: {gap.get('name', 'unspecified')}"
                        for gap in gaps
                        if isinstance(gap, dict)
                    ))


def main() -> None:
    st.set_page_config(page_title="Portfolio Agent Demo", page_icon="📈", layout="wide")
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] { background: #eef3f8; }
        [data-testid="stHeader"] { background: transparent; }
        .main .block-container {
            max-width: 1080px;
            padding: 2rem 2rem 4rem;
        }
        .hero {
            background: radial-gradient(circle at 90% 0%, rgba(114, 204, 222, .24), transparent 31%),
                        linear-gradient(125deg, #12263d 0%, #174b70 58%, #236b8a 100%);
            border: 1px solid rgba(255, 255, 255, .12);
            border-radius: 24px;
            box-shadow: 0 16px 34px rgba(20, 48, 75, .15);
            margin-bottom: 1.35rem;
            overflow: hidden;
            padding: 2rem 2.2rem 1.8rem;
        }
        .hero-eyebrow {
            color: #a8d9e8;
            font-size: .72rem;
            font-weight: 800;
            letter-spacing: .16em;
            text-transform: uppercase;
            margin-bottom: .8rem;
        }
        .hero-title {
            color: #fff;
            font-size: clamp(2.1rem, 5vw, 3.15rem);
            font-weight: 780;
            letter-spacing: -.045em;
            line-height: 1.04;
            margin: 0 0 .65rem;
        }
        .hero-subtitle {
            color: #d6e7ef;
            font-size: 1.03rem;
            line-height: 1.55;
            margin: 0;
            max-width: 700px;
        }
        .hero-agents {
            display: flex;
            flex-wrap: wrap;
            gap: .45rem;
            margin-top: 1.2rem;
        }
        .hero-agents span {
            border: 1px solid rgba(222, 241, 249, .26);
            border-radius: 999px;
            color: #eef8fb;
            font-size: .67rem;
            font-weight: 700;
            letter-spacing: .08em;
            padding: .28rem .62rem;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background: #fff;
            border: 1px solid #e1e8f0;
            border-radius: 16px;
            box-shadow: 0 5px 18px rgba(24, 48, 78, 0.045);
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(div[data-testid="stTextArea"]) {
            background: #fff;
            border: 1px solid #dce5ee;
            border-radius: 18px;
            box-shadow: 0 8px 24px rgba(24, 48, 78, .055);
            padding: 1.2rem 1.35rem 1.35rem;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] h3 {
            color: #142b43;
            letter-spacing: -.02em;
            margin-top: .1rem;
        }
        div[data-testid="stTextArea"] textarea,
        div[data-testid="stDateInput"] input {
            background: #fbfdff;
            border-color: #d9e3ed;
            border-radius: 11px;
        }
        div[data-testid="stExpander"] {
            background: #fff;
            border: 1px solid #dce5ee;
            border-radius: 14px;
        }
        div[data-testid="stButton"] button {
            border-radius: 11px;
            min-height: 3rem;
            text-align: left;
            white-space: normal;
            line-height: 1.45;
        }
        div[data-testid="stButton"] button[kind="secondary"] {
            background: #f8fbff;
            border-color: #d9e5f1;
            color: #243b56;
            min-height: 2.35rem;
            padding: 0.4rem 0.8rem;
        }
        div[data-testid="stButton"] button[kind="secondary"]:hover {
            background: #eef6ff;
            border-color: #78a9db;
            color: #154f88;
        }
        div[data-testid="stButton"] button[kind="primary"] {
            background: #1769aa !important;
            border-color: #1769aa !important;
            color: #fff !important;
            border-radius: 11px;
            min-height: 3.2rem;
            font-weight: 700;
        }
        div[data-testid="stButton"] button[kind="primary"]:hover {
            background: #10588f !important;
            border-color: #10588f !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        '<section class="hero">'
        '<div class="hero-eyebrow">Multi-agent financial research</div>'
        '<div class="hero-title">Portfolio Agent</div>'
        '<p class="hero-subtitle">Company, market, and macro research in one view.</p>'
        '<div class="hero-agents"><span>COORDINATOR</span><span>FUNDAMENTAL</span>'
        '<span>MACRO</span><span>QUANT</span><span>VALIDATOR</span></div>'
        '</section>',
        unsafe_allow_html=True,
    )

    panel_date = date.today().isoformat()
    with st.spinner("Refreshing the shared data panel…"):
        panel = _data_panel(panel_date)
    for warning in panel.get("warnings", []):
        st.warning(warning)
    if panel.get("warnings") and st.button("Retry data refresh", key="retry_data_panel"):
        _data_panel.clear()
        st.rerun()
    quant_panel = panel.get("quant") or {}
    macro_panel = panel.get("macro") or {}
    if macro_panel.get("no_new_vintages"):
        st.caption(
            "FRED checked through "
            f"{macro_panel.get('checked_through', panel_date)} · no new or revised values"
        )
    freshness = []
    if quant_panel.get("last_price_date"):
        freshness.append(f"prices through {quant_panel['last_price_date']}")
    if macro_panel.get("last_observation_date"):
        freshness.append(f"macro observations through {macro_panel['last_observation_date']}")
    if freshness:
        st.caption("Shared data panel · " + " · ".join(freshness))
    st.caption(f"Data refresh checked through {panel.get('run_date', panel_date)}")
    archive = panel.get("database") or {}
    if archive:
        st.caption(
            "Append-only archive · "
            f"{archive.get('quant_records', 0):,} price versions · "
            f"{archive.get('macro_records', 0):,} macro versions"
        )

    if "question_editor" not in st.session_state:
        st.session_state["question_editor"] = (
            st.session_state.get("question") or EXAMPLES[next(iter(EXAMPLES))]
        )

    with st.container(border=True):
        with st.form("analysis_form", clear_on_submit=False):
            st.markdown("### Your question")
            question = st.text_area(
                "Question",
                key="question_editor",
                height=120,
                help="Edit a suggested prompt or enter another finance question.",
                label_visibility="collapsed",
                placeholder="Type a finance question…",
            )
            left, right = st.columns([1, 2])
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
                st.markdown("<div style='height: 1.7rem'></div>", unsafe_allow_html=True)
                run = st.form_submit_button("Run analysis", type="primary", use_container_width=True)

    with st.expander("Try a question", expanded=False):
        for index, suggested_question in enumerate(EXAMPLES.values()):
            st.button(
                suggested_question,
                key=f"suggested_question_{index}",
                use_container_width=True,
                on_click=_set_question,
                args=(suggested_question,),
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
    if last_state and last_question == current_question:
        st.divider()
        _show_result(last_state, last_question)
    elif last_state and current_question:
        st.info("The question has changed since the last run. Click Run analysis to refresh the answer.")

    st.divider()
    st.caption("Explore routing and node-level traces in the separate LangGraph demo.")


if __name__ == "__main__":
    main()
