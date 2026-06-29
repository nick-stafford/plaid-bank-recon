"""
The reconciliation engine: the platform-neutral "brain."

It knows nothing about Plaid or QuickBooks. It takes two lists of normalized
transactions (bank side, books side) and pairs them up, then classifies the
result into matched / probable / exceptions. Adapters (Plaid, QuickBooks, Xero)
are responsible for turning their own data into this normalized Txn shape.

Amount convention (accounting-friendly):
    negative = money OUT (expense, payment)
    positive = money IN  (deposit, refund)
"""
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher


@dataclass
class Txn:
    id: str
    date: date
    amount: float          # signed: negative = out, positive = in
    description: str
    source: str = ""       # "bank" or "books"


@dataclass
class ReconResult:
    matched: list          # list of (bank_txn, book_txn, score)
    probable: list         # list of (bank_txn, book_txn, score) -- worth a glance
    bank_only: list        # in bank, not in books -> a missing entry to create
    book_only: list        # in books, not in bank -> outstanding / uncleared


def _similar(a, b):
    """0..1 fuzzy similarity between two descriptions."""
    return SequenceMatcher(None, (a or "").lower(), (b or "").lower()).ratio()


def reconcile(bank, books, date_window=4, amount_tol=0.005, strong=0.60):
    """
    Pair each bank transaction to at most one book transaction.

    A candidate must have the same amount (within amount_tol) and a date within
    date_window days. Among candidates we score by date closeness + description
    similarity, then greedily take the best, one to one.
    """
    books_left = list(books)
    matched, probable, bank_only = [], [], []

    for b in bank:
        candidates = []
        for k in books_left:
            same_amount = abs(b.amount - k.amount) <= amount_tol
            days_apart = abs((b.date - k.date).days)
            if same_amount and days_apart <= date_window:
                date_score = 1 - days_apart / (date_window + 1)
                desc_score = _similar(b.description, k.description)
                score = 0.5 * date_score + 0.5 * desc_score
                candidates.append((score, k))

        if not candidates:
            bank_only.append(b)
            continue

        candidates.sort(key=lambda x: x[0], reverse=True)
        score, best = candidates[0]
        books_left.remove(best)

        # Same day + same amount is a confident match even if the wording differs.
        if b.date == best.date or score >= strong:
            matched.append((b, best, score))
        else:
            probable.append((b, best, score))

    return ReconResult(matched, probable, bank_only, books_left)


# ---------- pretty printing (Windows console safe, no emojis) ----------
def _fmt(t):
    return f"{t.date}  {t.amount:>10.2f}  {t.description}"


def print_result(r):
    print("\n=== Reconciliation summary ===")
    print(f"  Matched:                {len(r.matched)}")
    print(f"  Probable (review):      {len(r.probable)}")
    print(f"  In bank, not in books:  {len(r.bank_only)}   -> create entry")
    print(f"  In books, not in bank:  {len(r.book_only)}   -> outstanding / uncleared")

    if r.matched:
        print("\n-- Matched --")
        for b, k, s in r.matched:
            print(f"  [{s:.0%}] {_fmt(b)}    <=>    books: {k.description}")
    if r.probable:
        print("\n-- Probable (needs a glance) --")
        for b, k, s in r.probable:
            print(f"  [{s:.0%}] {_fmt(b)}    <=>    books: {k.description}")
    if r.bank_only:
        print("\n-- In bank, missing from the books (create these) --")
        for b in r.bank_only:
            print(f"  {_fmt(b)}")
    if r.book_only:
        print("\n-- In books, not yet cleared the bank (outstanding) --")
        for k in r.book_only:
            print(f"  {_fmt(k)}")
    print()
