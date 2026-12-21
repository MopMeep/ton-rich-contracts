#!/usr/bin/env python3
"""
Fetch top TON accounts by GRAM balance using TON Center API v3.

Uses the official endpoint:
  GET /api/v3/topAccountsByBalance

Returns accounts sorted by balance (descending), then fetches account states
(code_hash, status) for classification in the next step.
"""

import json
import sys
import time
from pathlib import Path

import requests
import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_config():
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def toncenter_headers(api_key):
    return {"X-API-Key": api_key, "Accept": "application/json"}


def fetch_top_accounts(toncenter_url, api_key, limit):
    """Fetch top accounts by balance from TON Center API v3."""
    all_accounts = []
    offset = 0
    batch = 1000  # API max per request

    while len(all_accounts) < limit:
        to_fetch = min(batch, limit - len(all_accounts))
        url = f"{toncenter_url}/topAccountsByBalance"
        params = {"limit": to_fetch, "offset": offset}
        resp = requests.get(url, headers=toncenter_headers(api_key), params=params, timeout=60)
        if resp.status_code == 401:
            print("ERROR: 401 Unauthorized — check your TON Center API key", file=sys.stderr)
            sys.exit(1)
        resp.raise_for_status()
        batch_data = resp.json()
        if not batch_data:
            break
        all_accounts.extend(batch_data)
        offset += len(batch_data)
        if len(batch_data) < to_fetch:
            break  # No more accounts
        time.sleep(0.2)

    return all_accounts[:limit]


def main():
    config = load_config()
    api_key = config["toncenter"]["api_key"]
    base_url = config["toncenter"]["base_url"]
    limit = config["toncenter"]["limit"]

    if api_key == "YOUR_API_KEY_HERE" or not api_key:
        print("ERROR: Please set your TON Center API key in config.yaml", file=sys.stderr)
        sys.exit(1)

    print(f"Fetching top {limit} accounts by balance...", file=sys.stderr)
    accounts = fetch_top_accounts(base_url, api_key, limit)
    print(f"Fetched {len(accounts)} accounts", file=sys.stderr)

    results = []
    for acc in accounts:
        address = acc.get("account")
        balance_str = acc.get("balance", "0")
        try:
            balance_nanotons = int(balance_str)
        except (ValueError, TypeError):
            balance_nanotons = 0
        results.append({
            "address": address,
            "balance_nanotons": balance_nanotons,
            "balance_ton": balance_nanotons / 1e9,
            "code_hash": None,
            "status": None,
        })

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DATA_DIR / "balances_raw.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)

    print(f"Saved {len(results)} accounts to {out_path}", file=sys.stderr)
    print(f"Top 10 by balance:", file=sys.stderr)
    for r in results[:10]:
        print(f"  {r['address']}: {r['balance_ton']:,.2f} TON", file=sys.stderr)


if __name__ == "__main__":
    main()
