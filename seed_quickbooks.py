"""
Seed the QuickBooks sandbox FROM the Plaid bank feed, so we have two mostly-aligned
systems to reconcile against.

ADDITIVE ONLY. It creates new Purchase entries via the API. It never deletes or
edits anything — your existing QuickBooks data is untouched.

It records most of the bank's expense lines (the way a bookkeeper would), but
deliberately:
  - SKIPS a few bank lines           -> they show up as "in bank, not in books"
  - makes Starbucks messy            -> tests fuzzy description matching
  - dates Uber a day off             -> tests the date window
  - adds one book-only check         -> shows up as "outstanding"

Safe to re-run: it tags its entries and refuses to seed twice.

Run once:  python seed_quickbooks.py
"""
import sys
from datetime import timedelta

from qb import query, qb_post
from plaid_client import get_bank_transactions

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SEED_TAG = "PLAID_SEED_v1"

# --- guard: never double-seed ---
existing = query("select * from Purchase maxresults 1000").get("QueryResponse", {}).get("Purchase", [])
already = [p for p in existing if (p.get("PrivateNote") or "").startswith(SEED_TAG)]
if already:
    sys.exit(f"Already seeded: found {len(already)} entries tagged '{SEED_TAG}'. "
             "Nothing added. (Delete those in QB if you want a clean re-seed.)")

# --- accounts: a bank account to pay from + an expense account for the line ---
accts = query("select * from Account maxresults 200")["QueryResponse"]["Account"]
bank = next(a for a in accts if a["AccountType"] == "Bank")
expense = next(a for a in accts if a["AccountType"] == "Expense")
print(f"Paying from bank '{bank['Name']}', expensing to '{expense['Name']}'.\n")

# --- pull the bank feed; we only record the expense (outflow) lines in this seed ---
bank_txns = get_bank_transactions()
outflows = [t for t in bank_txns if t.amount < 0]

# Deliberately do NOT record these (they become "in bank, not in books"):
SKIP = ["AUTOMATIC PAYMENT", "CREDIT CARD", "GUSTO", "CD DEPOSIT", "United Airlines"]


def is_skipped(desc):
    return any(s.lower() in desc.lower() for s in SKIP)


def book_version(t):
    """Make a couple of entries deliberately imperfect to exercise the matcher."""
    desc, dt = t.description, t.date
    if "starbucks" in desc.lower():
        desc = "SBUX store 1124"            # messy wording -> fuzzy match
    if "uber" in desc.lower():
        dt = t.date + timedelta(days=1)     # a day off -> date window
    return desc, dt


def make_purchase(desc, dt, amount):
    return {
        "PaymentType": "Cash",
        "AccountRef": {"value": bank["Id"], "name": bank["Name"]},
        "PrivateNote": f"{SEED_TAG} - reconciliation test entry",
        "TxnDate": dt.isoformat(),
        "Line": [{
            "Amount": abs(amount),
            "DetailType": "AccountBasedExpenseLineDetail",
            "Description": desc,
            "AccountBasedExpenseLineDetail": {"AccountRef": {"value": expense["Id"], "name": expense["Name"]}},
        }],
    }


created, skipped = 0, 0
for t in outflows:
    if is_skipped(t.description):
        skipped += 1
        continue
    desc, dt = book_version(t)
    qb_post("purchase", make_purchase(desc, dt, t.amount))
    created += 1
    print(f"  recorded:   {dt}  {t.amount:>9.2f}  {desc}")

# One book-only entry (an outstanding check with no matching bank line):
oc_date = min(t.date for t in bank_txns)
qb_post("purchase", make_purchase("Office Depot supplies (outstanding check)", oc_date, -45.00))
created += 1
print(f"  book-only:  {oc_date}    -45.00  Office Depot (outstanding check)")

print(f"\nSeed complete. Created {created} entries; intentionally skipped {skipped} bank lines.")
print("Your existing QuickBooks data was not touched.")
print("\nNow run:  python demo_recon.py")
