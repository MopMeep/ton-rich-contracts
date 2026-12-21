#!/usr/bin/env python3
"""
Classify TON accounts as 'wallet' vs 'contract' using TON Center API v3.

Pipeline:
1. Load balances_raw.json (addresses + balances from fetch_balances.py).
2. Call GET /api/v3/accountStates (batch, up to 1000 addresses) to get
   code_hash and status for each account.
3. Accounts with status != 'active' (no deployed code) are skipped.
4. Compare code_hash against known wallet code hashes (Wallet V3/V4/V5,
   Highload, etc.). Non-matching active accounts are classified as contracts.
5. Enrich with TON Labels for category (DeFi, CEX, dApp, NFT, etc.).

Known wallet code hashes are stored in KNOWN_WALLET_CODE_HASHES below.
You should populate these by sampling known wallet addresses via accountStates
and recording their code_hash values.
"""

import json
import logging
import sys
import time
from pathlib import Path

import requests
import urllib3
import yaml

# Suppress ALL urllib3/requests debug output
urllib3.disable_warnings()
logging.getLogger("urllib3").setLevel(logging.CRITICAL)
logging.getLogger("requests").setLevel(logging.CRITICAL)
logging.getLogger("urllib3.connectionpool").setLevel(logging.CRITICAL)
logging.getLogger("urllib3.util").setLevel(logging.CRITICAL)
logging.getLogger("urllib3.connection").setLevel(logging.CRITICAL)

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Known wallet contract code hashes (hex SHA256 of the contract code cell).
# These are PLACEHOLDERS — populate by sampling known wallet addresses:
#   GET /api/v3/accountStates?address=<wallet_address>&include_boc=false
# then copy the code_hash value here.
KNOWN_WALLET_CODE_HASHES = {
    # "Wallet V3": "abc123...",
    # "Wallet V4": "def456...",
    # "Wallet V5": "ghi789...",
    # "Highload Wallet v3": "jkl012...",
}

BATCH_SIZE = 100  # accountStates max addresses per request (URL length limit)


def load_config():
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def toncenter_session(api_key):
    s = requests.Session()
    s.headers.update({
        "X-API-Key": api_key,
        "Accept": "application/json",
        "User-Agent": "ton-rich-contracts/1.0",
    })
    return s


def fetch_account_states(toncenter_url, api_key, addresses):
    """Fetch code_hash and status for a list of addresses (batched)."""
    session = toncenter_session(api_key)
    results = {}
    for i in range(0, len(addresses), BATCH_SIZE):
        batch = addresses[i : i + BATCH_SIZE]
        params = [("address", a) for a in batch]
        params.append(("include_boc", "false"))

        resp = session.get(
            f"{toncenter_url}/accountStates",
            params=params,
            timeout=60,
        )
        if resp.status_code == 401:
            print("ERROR: 401 Unauthorized — check your TON Center API key", file=sys.stderr)
            sys.exit(1)
        resp.raise_for_status()
        data = resp.json()
        accounts = data.get("accounts", [])
        for acct in accounts:
            addr = acct.get("address")
            results[addr] = {
                "code_hash": acct.get("code_hash"),
                "status": acct.get("status"),
            }
        time.sleep(0.2)
    return results


def load_labels():
    """Load TON Labels for address enrichment."""
    labels = {}
    try:
        resp = requests.get(
            "https://raw.githubusercontent.com/ton-studio/ton-labels/build/assets.json",
            timeout=30,
            headers={"User-Agent": "ton-rich-contracts/1.0"},
        )
        raw = resp.json()
        if isinstance(raw, dict):
            entries = raw.get("labels", list(raw.values()))
            for entry in entries:
                addr = entry.get("address") or entry.get("addr")
                if addr:
                    labels[addr] = entry
        elif isinstance(raw, list):
            for entry in raw:
                addr = entry.get("address") or entry.get("addr")
                if addr:
                    labels[addr] = entry
    except Exception as e:
        print(f"Warning: could not load TON Labels: {e}", file=sys.stderr)
    return labels


def classify_account(address, balance_info, states, labels, known_wallet_hashes):
    """Classify a single account."""
    state_info = states.get(address, {})
    code_hash = state_info.get("code_hash")
    status = state_info.get("status")

    # Not deployed / not active → skip
    if status != "active":
        return None

    classification = "contract"
    wallet_type = None
    label = labels.get(address, {})
    category = label.get("category", "") if isinstance(label, dict) else ""

    # Check against known wallet code hashes
    if code_hash and code_hash in known_wallet_hashes:
        classification = "wallet"
        wallet_type = known_wallet_hashes[code_hash]

    return {
        "address": address,
        "balance_ton": balance_info["balance_ton"],
        "balance_nanotons": balance_info["balance_nanotons"],
        "status": status,
        "code_hash": code_hash,
        "classification": classification,
        "wallet_type": wallet_type,
        "label_name": label.get("name", "") if isinstance(label, dict) else "",
        "label_category": category,
    }


def main():
    config = load_config()
    api_key = config["toncenter"]["api_key"]
    base_url = config["toncenter"]["base_url"]
    min_balance_ton = config["report"]["min_balance_ton"]
    top_n = config["report"]["top_n"]

    raw_path = DATA_DIR / "balances_raw.json"
    if not raw_path.exists():
        print("ERROR: Run fetch_balances.py first", file=sys.stderr)
        sys.exit(1)

    with open(raw_path) as f:
        raw_accounts = json.load(f)

    # Filter by minimum balance
    candidates = [a for a in raw_accounts if a["balance_ton"] >= min_balance_ton]
    addresses = [a["address"] for a in candidates]
    print(f"Fetching states for {len(addresses)} accounts (>= {min_balance_ton} TON)...", file=sys.stderr)

    states = fetch_account_states(base_url, api_key, addresses)

    labels = load_labels()

    classified = []
    balance_map = {a["address"]: a for a in candidates}
    for address in addresses:
        result = classify_account(address, balance_map[address], states, labels, KNOWN_WALLET_CODE_HASHES)
        if result is None:
            continue
        classified.append(result)

    # Filter to contracts only
    contracts = [c for c in classified if c["classification"] == "contract"]
    contracts.sort(key=lambda x: x["balance_nanotons"], reverse=True)
    contracts = contracts[:top_n]

    out_path = DATA_DIR / "classified.json"
    with open(out_path, "w") as f:
        json.dump(contracts, f, indent=2)

    wallets = [c for c in classified if c["classification"] == "wallet"]
    print(f"\nClassified {len(classified)} active accounts:", file=sys.stderr)
    print(f"  Contracts (non-wallet): {len(contracts)}", file=sys.stderr)
    print(f"  Wallets (excluded): {len(wallets)}", file=sys.stderr)
    print(f"Saved top {len(contracts)} contracts to {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
