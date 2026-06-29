"""
End-to-end reconciliation: the live Plaid bank feed vs your real QuickBooks books,
with a clean AI summary at the end.

Prereq: run `python seed_quickbooks.py` once first, so QB has a realistic,
mostly-aligned set of entries (additive; it never deletes anything).

Run:  python demo_recon.py
"""
import sys
from datetime import timedelta

from plaid_client import get_bank_transactions
from qb_client import get_book_transactions
from recon import reconcile, print_result
import recon_ai

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

print("\nPulling the live sandbox bank feed (Plaid)...")
bank = get_bank_transactions()
print(f"  {len(bank)} bank transactions.")

# Reconcile only the period the bank feed covers. This is a VIEW filter, so old
# QuickBooks data stays in QB untouched, it just doesn't clutter this run.
since = (min(t.date for t in bank) - timedelta(days=5)).isoformat()
print(f"Pulling QuickBooks books since {since}...")
books = get_book_transactions(since_date=since)
print(f"  {len(books)} book transactions.")

result = reconcile(bank, books)
print_result(result)

print("=== AI summary ===")
print(recon_ai.summarize(result))
print()
