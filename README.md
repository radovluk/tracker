# Hackathon on-chain tracker

Live dashboard of Team A and Team B activity on Arbitrum Sepolia: decoded transactions, deployed contracts, events and token transfers.

**Live:** https://radovluk.github.io/tracker/

## How it updates

`.github/workflows/update.yml` runs about every 10 minutes (and on every push, or by hand from the Actions tab). It:

1. pulls every transaction, internal transaction and token transfer for both wallets from the Etherscan v2 API (`scripts/fetch.py`),
2. reads each touched contract's bytecode and event logs and decodes calls and events against public signature databases (`scripts/decode.py`),
3. writes the tables (`scripts/build.py`) and builds a single static page from `template/` (`scripts/build_site.py`),
4. commits the new `index.html` to `main` when the on-chain data changed, and GitHub Pages serves it.

The Etherscan key lives in the repository secret `ETHERSCAN_API_KEY` and never reaches the page.

To run it locally: `pip install -r requirements.txt`, then `ESKEY=<your key> scripts/update.sh` and open `site/index.html`.
