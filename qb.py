"""
QuickBooks API client with automatic OAuth token refresh.

Same client as the quickbooks-test project, and it deliberately reads/writes the
SAME .env (the canonical QB token store), so the rotating refresh token stays in
sync across both projects. On a 401 it refreshes and retries once.
"""
import os
import re
import json
import base64
import requests
from dotenv import load_dotenv

# Share the canonical QuickBooks token store with the quickbooks-test project.
ENV_PATH = r"C:\Users\Nick\Projects\quickbooks-test\.env"
load_dotenv(ENV_PATH)

QB_BASE = os.getenv("QB_BASE_URL", "https://sandbox-quickbooks.api.intuit.com")
TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
MINOR = "70"

_state = {
    "access_token": os.getenv("QB_ACCESS_TOKEN"),
    "refresh_token": os.getenv("QB_REFRESH_TOKEN"),
    "realm_id": os.getenv("QB_REALM_ID"),
}
_client_id = os.getenv("QB_CLIENT_ID")
_client_secret = os.getenv("QB_CLIENT_SECRET")


def _set_env_var(key, value):
    """Update (or append) KEY=value as a single line in the .env file."""
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        content = f.read()
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    line = f"{key}={value}"
    content = pattern.sub(line, content) if pattern.search(content) else content.rstrip() + "\n" + line + "\n"
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write(content)


def refresh_access_token():
    """Exchange the refresh token for a new access token; persist both to .env."""
    if not _state["refresh_token"]:
        raise RuntimeError("No QB_REFRESH_TOKEN in .env — re-run the OAuth Playground once.")
    auth = base64.b64encode(f"{_client_id}:{_client_secret}".encode()).decode()
    resp = requests.post(
        TOKEN_URL,
        headers={
            "Authorization": f"Basic {auth}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        data={"grant_type": "refresh_token", "refresh_token": _state["refresh_token"]},
        timeout=30,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Token refresh failed ({resp.status_code}): {resp.text}\n"
                           "If this says 'invalid_grant', your refresh token expired (~100 days) "
                           "or was already rotated — grab a fresh pair from the OAuth Playground.")
    tok = resp.json()
    _state["access_token"] = tok["access_token"]
    _state["refresh_token"] = tok.get("refresh_token", _state["refresh_token"])  # rotated!
    _set_env_var("QB_ACCESS_TOKEN", _state["access_token"])
    _set_env_var("QB_REFRESH_TOKEN", _state["refresh_token"])
    print("Access token expired - refreshed automatically.")
    return _state["access_token"]


def _headers():
    return {
        "Authorization": f"Bearer {_state['access_token']}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _request(method, path, params=None, body=None):
    url = f"{QB_BASE}/v3/company/{_state['realm_id']}/{path}"
    params = dict(params or {}, minorversion=MINOR)
    for attempt in (1, 2):
        r = requests.request(
            method, url, headers=_headers(), params=params,
            data=json.dumps(body) if body is not None else None, timeout=30,
        )
        if r.status_code == 401 and attempt == 1:
            refresh_access_token()  # expired — refresh, then retry once
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"QuickBooks {method} {path} failed ({r.status_code}): {r.text}")
        return r.json()
    raise RuntimeError("QuickBooks request failed after token refresh.")


def qb_get(path, params=None):
    return _request("GET", path, params=params)


def qb_post(path, body):
    return _request("POST", path, body=body)


def query(q):
    return qb_get("query", {"query": q})


def realm_id():
    return _state["realm_id"]
