"""
Scalevault - Bank Reconciliation (Streamlit)

Pulls the bank feed (Plaid) and the books (QuickBooks), reconciles them, writes a
clean SVF summary, shows matches and exceptions with a reason on each, and lets you
create the missing entries with one click.

Built as render() so it can drop straight into a unified multipage Scalevault app.

Run:  python -m streamlit run app.py
"""
import base64
from datetime import timedelta

import pandas as pd
import streamlit as st

from plaid_client import get_bank_transactions
from qb_client import get_book_transactions
from qb import query, qb_post
from recon import reconcile
import recon_ai

st.set_page_config(page_title="Scalevault - Bank Reconciliation", page_icon="🪙", layout="wide")

# --- SVF coin logo (ported from the website's Logo.tsx) as a data URI ---
_SVF_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" role="img" aria-label="Scalevault Financial"><defs><linearGradient id="cm" x1="0" y1="0" x2="0.85" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="0.4" stop-color="#c8cdd3"/><stop offset="0.52" stop-color="#ffffff"/><stop offset="0.7" stop-color="#bcc1c8"/><stop offset="1" stop-color="#9aa0a8"/></linearGradient><radialGradient id="cf" cx="0.4" cy="0.34" r="0.85"><stop offset="0" stop-color="#1d1d21"/><stop offset="1" stop-color="#050506"/></radialGradient><radialGradient id="cg" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#ffffff" stop-opacity="0.95"/><stop offset="1" stop-color="#ffffff" stop-opacity="0"/></radialGradient></defs><circle cx="20" cy="20" r="19" fill="url(#cm)"/><circle cx="20" cy="20" r="18" fill="none" stroke="#7e848c" stroke-width="2.6" stroke-dasharray="0.7 1.5"/><circle cx="20" cy="20" r="15" fill="url(#cf)"/><circle cx="20" cy="20" r="15" fill="none" stroke="url(#cm)" stroke-width="1.1"/><text x="20" y="20.4" text-anchor="middle" dominant-baseline="central" font-family="system-ui, sans-serif" font-size="9.5" font-weight="700" letter-spacing="-0.5" fill="url(#cm)">SVF</text><circle cx="30.5" cy="11.5" r="3" fill="url(#cg)"/><path d="M30.5 8.7 L31.05 11 L33.3 11.5 L31.05 12 L30.5 14.3 L29.95 12 L27.7 11.5 L29.95 11 Z" fill="#ffffff"/></svg>"""
_logo_uri = "data:image/svg+xml;base64," + base64.b64encode(_SVF_LOGO_SVG.encode()).decode()

# --- SVF brand styling: brushed-silver buttons with a coin-rim outline ---
st.markdown(
    """
    <style>
    .stButton > button[kind="primary"],
    button[data-testid="baseButton-primary"],
    [data-testid="stBaseButton-primary"] {
        background: linear-gradient(180deg, #f6f7f9 0%, #d6dbe0 47%, #bcc2c9 53%, #ced3d8 100%);
        color: #16171b;
        border: 1px solid #8a9099;
        border-radius: 8px;
        font-weight: 700;
        letter-spacing: 0.4px;
        text-shadow: 0 1px 0 rgba(255, 255, 255, 0.6);
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.75), 0 2px 6px rgba(0, 0, 0, 0.18);
        transition: all 0.2s ease;
    }
    .stButton > button[kind="primary"]:hover,
    button[data-testid="baseButton-primary"]:hover,
    [data-testid="stBaseButton-primary"]:hover {
        background: linear-gradient(180deg, #ffffff 0%, #e1e6ea 47%, #c8ced4 53%, #d8dde2 100%);
        color: #050506;
        border-color: #c8cdd3;
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.9), 0 0 16px rgba(160, 166, 174, 0.5);
    }
    /* Hide Streamlit's default chrome for a clean, branded app */
    #MainMenu, footer, [data-testid="stToolbar"] { visibility: hidden; }
    [data-testid="stDecoration"] { display: none; }
    /* Trust / security pills */
    .svf-pill { display:inline-flex; align-items:center; gap:6px; font-size:0.72rem; font-weight:600;
        color:#44474d; background:#f1f2f4; border:1px solid #e0e2e6; border-radius:999px;
        padding:4px 11px; letter-spacing:0.2px; }
    .svf-pill-green { color:#1f7a52; background:#eaf6ef; border-color:#bfe6d0; }
    </style>
    """,
    unsafe_allow_html=True,
)


def load_reconciliation():
    bank = get_bank_transactions()
    since = (min(t.date for t in bank) - timedelta(days=5)).isoformat()
    books = get_book_transactions(since_date=since)
    return bank, books


@st.cache_data(ttl=300, show_spinner=False)
def get_post_accounts():
    accts = query("select * from Account maxresults 200")["QueryResponse"]["Account"]
    bank = next(a for a in accts if a["AccountType"] == "Bank")
    expense = next(a for a in accts if a["AccountType"] == "Expense")
    return bank, expense


def _rows(txns):
    return pd.DataFrame([{"Date": t.date, "Amount": t.amount, "Description": t.description} for t in txns])


def _rows_reason(txns, reasons):
    return pd.DataFrame([{"Date": t.date, "Amount": t.amount, "Description": t.description,
                          "Likely reason": reasons.get(t.id, "")} for t in txns])


def create_purchase(t, bank_acct, expense_acct):
    body = {
        "PaymentType": "Cash",
        "AccountRef": {"value": bank_acct["Id"], "name": bank_acct["Name"]},
        "PrivateNote": "Created from bank reconciliation",
        "TxnDate": t.date.isoformat(),
        "Line": [{
            "Amount": abs(t.amount),
            "DetailType": "AccountBasedExpenseLineDetail",
            "Description": t.description,
            "AccountBasedExpenseLineDetail": {"AccountRef": {"value": expense_acct["Id"], "name": expense_acct["Name"]}},
        }],
    }
    return qb_post("purchase", body)


def render():
    # --- Branded header: coin logo on a dark banner, silver-shimmer wordmark, gold accent ---
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,#1a1b1f 0%,#070708 100%);
                    border:1px solid #2c2d33; border-radius:16px; padding:18px 22px;
                    display:flex; align-items:center; gap:18px;
                    box-shadow:0 8px 28px rgba(0,0,0,0.22); margin:4px 0 8px;">
          <img src="{_logo_uri}" width="58" height="58" alt="Scalevault Financial"/>
          <div style="line-height:1.2;">
            <div style="font-family:system-ui,sans-serif; font-size:1.35rem; font-weight:800; letter-spacing:1px;
                        background:linear-gradient(90deg,#e9eaed 0%,#ffffff 50%,#bcc1c8 100%);
                        -webkit-background-clip:text; background-clip:text; color:transparent;">
              SCALEVAULT FINANCIAL
            </div>
            <div style="font-size:0.78rem; font-weight:600; letter-spacing:2.5px; text-transform:uppercase; color:#e8b24c;">
              Bank Reconciliation
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        "<p style='color:#57534e; font-size:0.92rem; margin-top:2px;'>"
        "Match the bank to your books, <b style='color:#a9781f;'>SVF Tools</b> flag what's off, you approve every change."
        "</p>",
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <div style="display:flex; gap:8px; flex-wrap:wrap; margin:2px 0 14px;">
          <span class="svf-pill">🔒 Encrypted connection</span>
          <span class="svf-pill svf-pill-green">● Bank · Plaid</span>
          <span class="svf-pill svf-pill-green">● QuickBooks · Online</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Compute once per run; persist across the reruns the table interactions cause.
    if st.button("🔄 Reconcile with SVF Tools", type="primary"):
        with st.spinner("Reconciling with the SVF Tools Library…"):
            bank, books = load_reconciliation()
            result = reconcile(bank, books)
            try:
                summary = recon_ai.summarize(result)
            except Exception as e:
                summary = f"Summary unavailable ({e})."
            try:
                miss_r, out_r = recon_ai.explain_exceptions(result)
            except Exception:
                miss_r, out_r = [""] * len(result.bank_only), [""] * len(result.book_only)
        st.session_state.result = result
        st.session_state.summary = summary
        st.session_state.missing_reasons = {t.id: r for t, r in zip(result.bank_only, miss_r)}
        st.session_state.outstanding_reasons = {t.id: r for t, r in zip(result.book_only, out_r)}

    result = st.session_state.get("result")
    if result is None:
        st.info("Click **Reconcile with SVF Tools** to pull the latest bank feed and books and match them.")
        _footer()
        return

    # --- SVF summary (clean, direct) ---
    summary_html = st.session_state.get("summary", "").replace("\n", "<br>")
    st.markdown(
        "<div style='border-left:4px solid #a9781f;background:#faf8f4;padding:12px 16px;"
        "border-radius:8px;margin:4px 0 18px;'>"
        "<div style='font-size:0.72rem;color:#a9781f;font-weight:800;letter-spacing:1px;margin-bottom:4px;'>SVF SUMMARY</div>"
        f"<div style='color:#1c1917;font-size:0.95rem;line-height:1.5;'>{summary_html}</div></div>",
        unsafe_allow_html=True,
    )

    missing_reasons = st.session_state.get("missing_reasons", {})
    outstanding_reasons = st.session_state.get("outstanding_reasons", {})

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Matched", len(result.matched))
    c2.metric("Needs review", len(result.probable))
    c3.metric("Missing from books", len(result.bank_only))
    c4.metric("Outstanding", len(result.book_only))

    t_match, t_missing, t_out = st.tabs([
        f"Matched ({len(result.matched)})",
        f"Missing from books ({len(result.bank_only)})",
        f"Outstanding ({len(result.book_only)})",
    ])

    with t_match:
        if result.matched:
            df = pd.DataFrame([{
                "Confidence": f"{s:.0%}", "Date": b.date, "Amount": b.amount,
                "Bank": b.description, "Books": k.description,
            } for b, k, s in result.matched])
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.write("No matches yet.")

    with t_missing:
        st.write("Hit the **bank** but not in the **books**. Tick the expenses you want, then post them to QuickBooks.")
        expenses = [t for t in result.bank_only if t.amount < 0]
        inflows = [t for t in result.bank_only if t.amount >= 0]

        if expenses:
            df = pd.DataFrame([{"Create": False, "Date": t.date, "Amount": t.amount,
                                "Description": t.description,
                                "Likely reason": missing_reasons.get(t.id, "")} for t in expenses])
            edited = st.data_editor(
                df, use_container_width=True, hide_index=True, key="missing_editor",
                column_config={"Create": st.column_config.CheckboxColumn(required=True)},
                disabled=["Date", "Amount", "Description", "Likely reason"],
            )
            chosen = [expenses[i] for i in range(len(expenses)) if bool(edited.iloc[i]["Create"])]
            if st.button(f"Create {len(chosen)} selected in QuickBooks", disabled=not chosen, type="primary"):
                bank_acct, expense_acct = get_post_accounts()
                for t in chosen:
                    create_purchase(t, bank_acct, expense_acct)
                st.success(f"Created {len(chosen)} entries in QuickBooks. Click Reconcile again to refresh.")
        else:
            st.write("No missing expenses.")

        if inflows:
            st.markdown("**Deposits / credits** (these need a deposit entry, one-click support coming soon):")
            st.dataframe(_rows_reason(inflows, missing_reasons), use_container_width=True, hide_index=True)

    with t_out:
        st.write("In the **books** but not yet on the **bank**, outstanding checks, deposits in transit, or older entries.")
        if result.book_only:
            st.dataframe(_rows_reason(result.book_only, outstanding_reasons), use_container_width=True, hide_index=True)
        else:
            st.write("Nothing outstanding.")

    _footer()


def _footer():
    st.markdown(
        "<hr style='border:none; border-top:1px solid #e7e5e1; margin:30px 0 10px;'>"
        "<p style='text-align:center; font-size:0.74rem; color:#9a958d;'>"
        "🔒 Scalevault Financial — encrypted in transit · nothing posts to your books without your approval"
        "</p>",
        unsafe_allow_html=True,
    )


render()
