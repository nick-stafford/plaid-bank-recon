"""
AI layer for reconciliation.

Turns the match result into a short, plain-English readout a business owner can
absorb in ten seconds. Deliberately terse and direct. Uses Groq (free tier);
the API key falls back to the JobScanner / quickbooks-test .env like the receipt tool.
"""
import os
import json
from dotenv import dotenv_values
from groq import Groq

GROQ_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_KEY:
    for _p in (r"C:\Users\Nick\Projects\JobScanner\.env",
               r"C:\Users\Nick\Projects\quickbooks-test\.env"):
        if os.path.exists(_p):
            GROQ_KEY = dotenv_values(_p).get("GROQ_API_KEY")
            if GROQ_KEY:
                break

MODEL = "llama-3.3-70b-versatile"


def available():
    return bool(GROQ_KEY)


def _line(t):
    return f"{t.date}  {t.amount:.2f}  {t.description}"


def summarize(result, max_items=30):
    """Return a clean, direct 3-4 sentence summary of the reconciliation."""
    if not GROQ_KEY:
        return "AI summary unavailable (no GROQ_API_KEY found)."

    bank_only = "\n".join(_line(t) for t in result.bank_only[:max_items]) or "none"
    book_only = "\n".join(_line(t) for t in result.book_only[:max_items]) or "none"
    missing_total = sum(abs(t.amount) for t in result.bank_only)
    outstanding_total = sum(abs(t.amount) for t in result.book_only)

    prompt = (
        "You are a sharp bookkeeper writing for a busy business owner. "
        "Summarize this bank reconciliation. Be very clean and direct. "
        "Maximum 4 short sentences. No preamble, no 'here is', no bullet symbols. "
        "Sentence 1: are the books basically in shape or not. "
        "Then: what needs attention, grouped by what the items obviously are "
        "(payroll, card payments, deposits, subscriptions). "
        "Cite only the two exact dollar totals provided below (missing and outstanding). "
        "Never invent numbers and never put dollar amounts on individual items or categories. "
        "End with the single most important next action.\n\n"
        f"MATCHED: {len(result.matched)} items reconciled cleanly.\n"
        f"MISSING FROM BOOKS: ${missing_total:,.2f} total across {len(result.bank_only)} items.\n"
        f"OUTSTANDING: ${outstanding_total:,.2f} total across {len(result.book_only)} items.\n\n"
        f"MISSING-FROM-BOOKS ITEMS:\n{bank_only}\n\n"
        f"OUTSTANDING ITEMS:\n{book_only}\n"
    )

    client = Groq(api_key=GROQ_KEY)
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()


def explain_exceptions(result, max_items=40):
    """
    Return (missing_reasons, outstanding_reasons): two lists aligned to
    result.bank_only and result.book_only, each a short plain-English reason the
    item is unreconciled (what it likely is / what to check).
    """
    n_miss, n_out = len(result.bank_only), len(result.book_only)
    if not GROQ_KEY:
        return [""] * n_miss, [""] * n_out

    def numbered(txns):
        return "\n".join(f"{i}: {t.date} {t.amount:.2f} {t.description}"
                         for i, t in enumerate(txns[:max_items])) or "none"

    prompt = (
        "You are a sharp bookkeeper. For each transaction, give a very short reason "
        "(max 8 words) for why it is unreconciled: what it most likely is, or what to check. "
        "Plain and direct. No dollar amounts. Examples: 'Payroll run, not yet recorded', "
        "'Likely a transfer, not an expense', 'Bank interest, easy to miss', "
        "'Outstanding check, not cleared yet', 'Possible duplicate entry'.\n"
        "Return ONLY JSON of this shape: "
        '{"missing": {"0": "reason", "1": "reason"}, "outstanding": {"0": "reason"}}.\n\n'
        "MISSING FROM BOOKS (in the bank, not recorded):\n" + numbered(result.bank_only) + "\n\n"
        "OUTSTANDING (in the books, not on the bank):\n" + numbered(result.book_only) + "\n"
    )

    client = Groq(api_key=GROQ_KEY)
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        response_format={"type": "json_object"},
    )
    data = json.loads(resp.choices[0].message.content)
    miss = data.get("missing", {})
    out = data.get("outstanding", {})
    return ([miss.get(str(i), "") for i in range(n_miss)],
            [out.get(str(i), "") for i in range(n_out)])
