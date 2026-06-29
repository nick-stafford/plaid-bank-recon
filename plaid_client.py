"""
Plaid adapter: turns the Plaid sandbox bank feed into normalized Txn objects
the reconciliation engine understands. This is the ONLY file that knows about
Plaid. Swap it for a different bank source and the engine never changes.

It persists the bank connection (access token) in .env and reuses it, so every
run sees the SAME, fully-loaded feed. That is also the correct production pattern:
you connect a bank once and keep its access token, you don't re-link every time.
"""
import os
import re
import time
from dotenv import load_dotenv

import plaid
from plaid.api import plaid_api
from plaid.model.products import Products
from plaid.model.sandbox_public_token_create_request import SandboxPublicTokenCreateRequest
from plaid.model.item_public_token_exchange_request import ItemPublicTokenExchangeRequest
from plaid.model.transactions_sync_request import TransactionsSyncRequest

from recon import Txn

ENV_PATH = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(ENV_PATH)


def _set_env(key, value):
    """Update (or append) KEY=value as a single line in .env."""
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    line = f"{key}={value}"
    content = pattern.sub(line, content) if pattern.search(content) else content.rstrip() + "\n" + line + "\n"
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write(content)


def _client():
    config = plaid.Configuration(
        host=plaid.Environment.Sandbox,
        api_key={
            "clientId": os.getenv("PLAID_CLIENT_ID"),
            "secret": os.getenv("PLAID_SECRET"),
        },
    )
    return plaid_api.PlaidApi(plaid.ApiClient(config))


def _access_token(client):
    """Reuse the saved bank connection, or create one (once) and persist it."""
    token = os.getenv("PLAID_ACCESS_TOKEN")
    if token:
        return token
    pt = client.sandbox_public_token_create(
        SandboxPublicTokenCreateRequest(
            institution_id="ins_109508",
            initial_products=[Products("transactions")],
        )
    )
    token = client.item_public_token_exchange(
        ItemPublicTokenExchangeRequest(public_token=pt.public_token)
    ).access_token
    _set_env("PLAID_ACCESS_TOKEN", token)
    return token


def get_bank_transactions():
    """
    Pull the full bank feed as normalized Txn objects.

    Drains every page, and waits out the sandbox's initial-load lag (it can report
    'no more' before all history has settled), so the count is stable run to run.
    """
    client = _client()
    access_token = _access_token(client)

    by_id, cursor, idle = {}, None, 0
    for _ in range(30):
        req = (TransactionsSyncRequest(access_token=access_token) if cursor is None
               else TransactionsSyncRequest(access_token=access_token, cursor=cursor))
        resp = client.transactions_sync(req)
        before = len(by_id)
        for t in resp.added:
            by_id[t.transaction_id] = t
        cursor = resp.next_cursor

        if resp.has_more:
            idle = 0
            continue
        idle = 0 if len(by_id) > before else idle + 1   # keep checking for late history
        if idle >= 3 and by_id:
            break
        time.sleep(1)

    return [
        Txn(
            id=t.transaction_id,
            date=t.date,
            amount=-float(t.amount),          # Plaid: positive = out -> flip to negative = out
            description=(t.merchant_name or t.name),
            source="bank",
        )
        for t in by_id.values()
    ]
