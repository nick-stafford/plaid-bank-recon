"""
Plaid sandbox connection test for the bank reconciliation engine.

Creates a sandbox bank connection (no Link UI needed in sandbox), then pulls
transactions and prints them. This is the BANK SIDE of reconciliation, the feed
we'll match against the QuickBooks book entries.

Run:  python plaid_test.py
"""
import os
import sys
import time
from dotenv import load_dotenv

import plaid
from plaid.api import plaid_api
from plaid.model.products import Products
from plaid.model.sandbox_public_token_create_request import SandboxPublicTokenCreateRequest
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest

load_dotenv()

try:
    sys.stdout.reconfigure(encoding="utf-8")  # avoid Windows cp1252 crashes on odd characters
except Exception:
    pass

CLIENT_ID = os.getenv("PLAID_CLIENT_ID")
SECRET = os.getenv("PLAID_SECRET")
if not CLIENT_ID or not SECRET:
    sys.exit("Missing PLAID_CLIENT_ID or PLAID_SECRET in .env")

config = plaid.Configuration(
    host=plaid.Environment.Sandbox,
    api_key={"clientId": CLIENT_ID, "secret": SECRET},
)
client = plaid_api.PlaidApi(plaid.ApiClient(config))

# 1. Create a sandbox bank item (First Platypus Bank) with the transactions product
print("\nCreating a sandbox bank connection...")
pt = client.sandbox_public_token_create(
    SandboxPublicTokenCreateRequest(
        institution_id="ins_109508",  # First Platypus Bank (sandbox test bank)
        initial_products=[Products("transactions")],
    )
)

# 2. Exchange the public token for an access token (what you use to pull data)
access_token = client.item_public_token_exchange(
    ItemPublicTokenExchangeRequest(public_token=pt.public_token)
).access_token
print("Connected. Pulling transactions...")

# 3. Pull transactions via /transactions/sync (retry until the sandbox data is ready)
added, cursor = [], None
for _ in range(8):
    req = (TransactionsSyncRequest(access_token=access_token) if cursor is None
           else TransactionsSyncRequest(access_token=access_token, cursor=cursor))
    resp = client.transactions_sync(req)
    added.extend(resp.added)
    cursor = resp.next_cursor
    if resp.has_more:
        continue
    if added:
        break
    time.sleep(2)  # sandbox transactions not ready yet, wait and retry

print(f"\nPulled {len(added)} bank transactions. First 15:\n")
for t in added[:15]:
    money_out = t.amount > 0          # Plaid: positive = money leaving the account
    sign = "-" if money_out else "+"
    name = t.merchant_name or t.name
    print(f"   {t.date}   {sign}${abs(t.amount):>9.2f}   {name}")

print("\nPlaid sandbox works. This is the bank feed we'll reconcile against QuickBooks.\n")
