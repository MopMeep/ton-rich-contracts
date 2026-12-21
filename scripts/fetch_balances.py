#!/usr/bin/env python3
"""
Fetch top TON accounts by GRAM balance using TON Center API v3.

Notes:
- TON Center API v3 does not directly expose a "top accounts by balance" endpoint.
- We fetch balances for a candidate set of addresses and rank them locally.
- Candidate addresses come from: known labels, recent transactions, and
  commonly referenced contract addresses.
- For a production deployment, consider using Dune's `ton.accounts` table
  or the TON Data Lake instead.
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


def get_address_info(toncenter_url, api_key, address):
    """Get extended address information including balance and state."""
    url = f"{toncenter_url}/accounts/get-extended-address-information"
    params = {"address": address}
    resp = requests.get(url, headers=toncenter_headers(api_key), params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data


def get_balance(toncenter_url, api_key, address):
    """Get balance in nanotons for a single address."""
    url = f"{toncenter_url}/accounts/get-address-balance"
    params = {"address": address}
    resp = requests.get(url, headers=toncenter_headers(api_key), params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return int(data.get("balance", 0))


def is_initialized(address_info):
    """Check if the account has deployed code (is initialized)."""
    # state can be: active, uninitialized, frozen
    state = address_info.get("state", "")
    return state.lower() == "active"


def load_candidate_addresses():
    """Load candidate addresses from TON Labels and other sources."""
    candidates = set()

    # Try to fetch TON Labels
    try:
        import urllib.request
        with urllib.request.urlopen("https://raw.githubusercontent.com/ton-studio/ton-labels/build/assets.json", timeout=30) as r:
            labels = json.load(r)
        # labels is typically a dict or list of {address, name, category, ...}
        if isinstance(labels, dict):
            for entry in labels.values() if "labels" not in labels else labels.get("labels", []):
                addr = entry.get("address") or entry.get("addr")
                if addr:
                    candidates.add(addr)
        elif isinstance(labels, list):
            for entry in labels:
                addr = entry.get("address") or entry.get("addr")
                if addr:
                    candidates.add(addr)
    except Exception as e:
        print(f"Warning: could not fetch TON Labels: {e}", file=sys.stderr)

    # Add some well-known TON contract addresses as seeds
    seed_addresses = [
        # USDT master (example)
        "EQCxE6mUtQJKFnGfaROTKOt1lZbDiiX1kCixRv7Nw2Id_sDs",
    ]
    candidates.update(seed_addresses)

    return list(candidates)


def main():
    config = load_config()
    api_key = config["toncenter"]["api_key"]
    base_url = config["toncenter"]["base_url"]
    limit = config["toncenter"]["limit"]

    if api_key == "YOUR_API_KEY_HERE" or not api_key:
        print("ERROR: Please set your TON Center API key in config.yaml", file=sys.stderr)
        sys.exit(1)

    candidates = load_candidate_addresses()
    print(f"Fetched {len(candidates)} candidate addresses", file=sys.stderr)

    results = []
    for i, addr in enumerate(candidates[:limit]):
        try:
            info = get_address_info(base_url, api_key, addr)
            if not is_initialized(info):
                continue
            balance = int(info.get("balance", 0))
            results.append({
                "address": addr,
                "balance_nanotons": balance,
                "balance_ton": balance / 1e9,
                "state": info.get("state"),
                "code_hash": info.get("code_hash"),
            })
            print(f"[{i+1}/{min(len(candidates), limit)}] {addr}: {balance/1e9:.2f} TON ({info.get('state')})", file=sys.stderr)
        except Exception as e:
            print(f"[{i+1}/{min(len(candidates), limit)}] {addr}: ERROR {e}", file=sys.stderr)
        time.sleep(0.2)  # rate limiting

    # Sort by balance descending
    results.sort(key=lambda x: x["balance_nanotons"], reverse=True)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DATA_DIR / "balances_raw.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2)

    print(f"\nSaved {len(results)} initialized accounts to {out_path}", file=sys.stderr)
    print(f"Top 10 by balance:", file=sys.stderr)
    for r in results[:10]:
        print(f"  {r['address']}: {r['balance_ton']:.2f} TON", file=sys.stderr)


if __name__ == "__main__":
    main()
