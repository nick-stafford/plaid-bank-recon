# Bank Reconciliation Engine (Plaid ↔ QuickBooks)

Automated bank-to-books reconciliation: pull transactions from a bank feed (Plaid) and from the
accounting ledger (QuickBooks), then match them with a description-weighted, duplicate-aware scoring
engine and surface only the exceptions. Includes an AI-written summary of what reconciled and what didn't.

## Why
Manual reconciliation is slow and error-prone, it's where duplicate payments, missing entries, and
miscodings hide. This engine does the matching in seconds and flags only what needs a human.

## How it works
- **Adapters** pull data behind clean interfaces: `plaid_client.py` (bank feed) and `qb_client.py` /
  `qb.py` (QuickBooks ledger), so the core engine is platform-neutral.
- **`recon.py`** is the matching engine: scores candidate pairs on amount, date proximity, and
  description similarity, is duplicate-aware (won't double-match), and classifies each item as
  matched, unmatched, or an exception.
- **`recon_ai.py`** uses an LLM (Groq) to write a plain-English reconciliation summary.
- **`app.py`** is a Streamlit UI to run it and review results.

## Tech
Python · Streamlit · Plaid API (sandbox) · QuickBooks · Groq LLM · pandas

## Run
```bash
pip install -r requirements.txt
# add your keys to a .env file (see below) — never commit it
python -m streamlit run app.py
```

### Environment
Create a `.env` (gitignored) with your own sandbox credentials:
```
PLAID_CLIENT_ID=...
PLAID_SECRET=...
GROQ_API_KEY=...
```

## Notes
- Uses the **Plaid sandbox** and synthetic/seed QuickBooks data, no real financial data.
- Secrets live only in `.env`, which is gitignored.

---
Part of a finance-automation portfolio by [Nick Stafford](https://github.com/nick-stafford).
