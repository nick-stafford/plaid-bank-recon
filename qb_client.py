"""
QuickBooks adapter: pulls recorded transactions (the BOOKS side) and returns them
as normalized Txn objects. The only file here that knows about QuickBooks.
Reuses qb.py (the auto-refreshing client).

Read-only — it only queries; it never creates or deletes.
"""
from datetime import datetime

from qb import query
from recon import Txn


def _to_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _purchase_desc(p):
    """Best readable label for a purchase: payee -> line description -> note."""
    ent = p.get("EntityRef") or {}
    if ent.get("name"):
        return ent["name"]
    for ln in p.get("Line", []):
        if ln.get("Description"):
            return ln["Description"]
    return p.get("PrivateNote") or f"Purchase {p.get('Id')}"


def _deposit_desc(d):
    for ln in d.get("Line", []):
        if ln.get("Description"):
            return ln["Description"]
    return d.get("PrivateNote") or f"Deposit {d.get('Id')}"


def get_book_transactions(since_date=None):
    """
    Pull recorded transactions as normalized Txn (negative = out, positive = in).
    since_date ('YYYY-MM-DD') limits to a period; it filters the VIEW only and
    never changes any QuickBooks data.
    """
    where = f" where TxnDate >= '{since_date}'" if since_date else ""
    txns = []

    purchases = query(f"select * from Purchase{where} maxresults 500") \
        .get("QueryResponse", {}).get("Purchase", [])
    for p in purchases:
        txns.append(Txn(
            id=f"P{p['Id']}",
            date=_to_date(p["TxnDate"]),
            amount=-float(p["TotalAmt"]),      # a purchase is money out
            description=_purchase_desc(p),
            source="books",
        ))

    deposits = query(f"select * from Deposit{where} maxresults 500") \
        .get("QueryResponse", {}).get("Deposit", [])
    for d in deposits:
        txns.append(Txn(
            id=f"D{d['Id']}",
            date=_to_date(d["TxnDate"]),
            amount=float(d["TotalAmt"]),       # a deposit is money in
            description=_deposit_desc(d),
            source="books",
        ))

    return txns
