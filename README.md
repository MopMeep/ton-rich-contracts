# ton-rich-contracts

A daily-updated list of the **richest TON accounts that are smart contracts (not default wallets)**, ranked by GRAM balance.

## Why this exists

On TON, **every active account is a smart contract** — wallets (Wallet V3/V4/V5) are just standard contract implementations. There's no protocol-level difference between a "user wallet" and a "smart contract." This project identifies accounts that hold significant GRAM but are **not** default wallet implementations, surfacing the actual deployed contracts (DeFi vaults, jetton minters, NFT collections, DAO treasuries, etc.) with the most value locked.

## Data sources

- **TON Center API v3** — account balances and state
- **TON Labels** (`ton-studio/ton-labels`) — address labels to identify known contracts, CEXs, and dApps
- **Actonscan** — contract verification and ABI information
- **Dune Analytics** — optional SQL-based cross-check

## Project structure

```
ton-rich-contracts/
├── README.md
├── requirements.txt
├── config.yaml
├── scripts/
│   ├── fetch_balances.py      # Fetch top accounts by balance from TON Center
│   ├── classify.py            # Classify each account as wallet vs contract
│   └── generate_report.py     # Generate the markdown report
├── data/
│   ├── rich_contracts.md      # Generated markdown report
│   ├── rich_contracts.csv     # Same data as CSV with Tonscan.org links
│   ├── balances_raw.json      # Raw balance data
│   └── classified.json        # Classified contract accounts
└── .github/workflows/
    └── daily_update.yml       # Scheduled GitHub Action
```

## How it works

1. **Fetch**: Query TON Center API v3 for the top accounts by GRAM balance
2. **Classify**: For each account, check whether it has deployed code and whether its code matches known wallet templates (Wallet V3/V4/V5, Highload, etc.)
3. **Label**: Enrich with TON Labels to identify known DeFi, CEX, and dApp contracts
4. **Report**: Generate a ranked markdown table of non-wallet contracts

## Running locally

```bash
# Install dependencies
pip install -r requirements.txt

# Copy config and add your TON Center API key
cp config.yaml.example config.yaml
# Edit config.yaml with your API key

# Run the full pipeline
python scripts/fetch_balances.py
python scripts/classify.py
python scripts/generate_report.py
```

## Getting a TON Center API key

1. Go to https://toncenter.com/
2. Sign up and create an API key
3. Add it to `config.yaml` under `toncenter.api_key`

## License

MIT
