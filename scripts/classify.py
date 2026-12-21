#!/usr/bin/env python3
"""
Classify TON accounts as 'wallet' vs 'contract'.

Approach:
1. For each account, fetch its code hash from TON Center.
2. Compare against known wallet code hashes (Wallet V3, V4, V5, Highload, etc.).
3. Accounts with deployed code that does NOT match known wallet templates are
   classified as 'contracts'.
4. Enrich with TON Labels for category (DeFi, CEX, dApp, NFT, etc.).

Known wallet code hashes are stored in wallets.json and can be updated
by sampling known wallet addresses and recording their code hashes.
"""

import json
import sys
import time
from pathlib import Path

import requests
import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SCRIPTS_DIR = Path(__file__).resolve().parent

# Known wallet contract code hashes (SHA256 of the contract code cell).
# These are examples — you should populate these by sampling real wallet addresses.
KNOWN_WALLET_CODE_HASHES = {
    # "Wallet V3": "abc123...",
    # "Wallet V4": "def456...",
    # "Wallet V5": "ghi789...",
    # "Highload Wallet v3": "jkl012...",
}


def load_config():
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def toncenter_headers(api_key):
    return {"X-API-Key": api_key, "Accept": "application/json"}


def get_extended_address_info(toncenter_url, api_key, address):
    url = f"{toncenter_url}/accounts/get-extended-address-information"
    params = {"address": address}
    resp = requests.get(url, headers=toncenter_headers(api_key), params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()


def load_labels():
    """Load TON Labels for address enrichment."""
    labels = {}
    try:
        import urllib.request
        with urllib.request.urlopen(
            "https://raw.githubusercontent.com/ton-studio/ton-labels/build/assets.json",
            timeout=30,
        ) as r:
            raw = json.load(r)
        if isinstance(raw, dict):
            entries = raw.get("labels", raw.values() if "labels" not in raw else [])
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


def classify_account(address_info, labels, known_wallet_hashes):
    """Classify a single account as wallet or contract."""
    address = address_info["address"]
    code_hash = address_info.get("code_hash", "")
    state = address_info.get("state", "")

    # Default: treat as contract
    classification = "contract"
    wallet_type = None
    label = labels.get(address, {})
    category = label.get("category", "") if isinstance(label, dict) else ""

    # Check against known wallet code hashes
    if code_hash and code_hash in known_wallet_hashes:
        classification = "wallet"
        wallet_type = known_wallet_hashes[code_hash]

    # Heuristic: if the label explicitly says it's a wallet/exchange custodial wallet
    wallet_keywords = ["wallet", "exchange", "cex", "custodial"]
    if any(kw in category.lower() for kw in wallet_keywords):
        # Only override to wallet if we're not already confident it's a contract
        # with a distinct code hash. Labels can be noisy.
        pass

    return {
        "address": address,
        "balance_ton": address_info["balance_ton"],
        "balance_nanotons": address_info["balance_nanotons"],
        "state": state,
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

    # Load raw balances from previous step
    raw_path = DATA_DIR / "balances_raw.json"
    if not raw_path.exists():
        print("ERROR: Run fetch_balances.py first", file=sys.stderr)
        sys.exit(1)

    with open(raw_path) as f:
        raw_accounts = json.load(f)

    labels = load_labels()

    classified = []
    for i, acc in enumerate(raw_accounts):
        if acc["balance_ton"] < min_balance_ton:
            continue
        # Re-fetch to get code_hash if missing (raw fetch may not include it)
        if not acc.get("code_hash"):
            try:
                info = get_extended_address_info(base_url, api_key, acc["address"])
                acc["code_hash"] = info.get("code_hash", "")
                acc["state"] = info.get("state", "")
                time.sleep(0.2)
            except Exception as e:
                print(f"Warning: could not re-fetch {acc['address']}: {e}", file=sys.stderr)

        result = classify_account(acc, labels, KNOWN_WALLET_CODE_HASHES)
        classified.append(result)
        print(f"[{i+1}/{len(raw_accounts)}] {acc['address']}: {result['classification']} ({result['label_category']})", file=sys.stderr)

    # Filter to contracts only
    contracts = [c for c in classified if c["classification"] == "contract"]
    contracts.sort(key=lambda x: x["balance_nanotons"], reverse=True)
    contracts = contracts[:top_n]

    out_path = DATA_DIR / "classified.json"
    with open(out_path, "w") as f:
        json.dump(contracts, f, indent=2)

    print(f"\nClassified {len(classified)} accounts, {len(contracts)} are contracts (non-wallet)", file=sys.stderr)
    print(f"Saved to {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
