# GeckoPay — Pay with Any Solana Token

> **Fiat-Priced Solana Pay Consumer Checkout powered by CoinGecko Live FX & Onchain Liquidity Guard.**
> Built for the **Superteam Earn × CoinGecko Long Tail Hackathon — Track 4: Consumer Apps**.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/ChangChang-JiuJiu/geckopay-solana)

---

## Why GeckoPay?

Real-world merchants think in **EUR, JPY, GBP, USD, PHP, CNY, SGD, CAD, BRL** and want predictable **USDC** settlement. Everyday Solana users hold a long tail of tokens (`SOL`, `BONK`, `JUP`, `RAY`, `WIF`, or niche SPL tokens) and shouldn't have to open a DEX, check slippage math, or calculate FX rates at the cash register.

**GeckoPay** hides all FX math, onchain pool-depth checks, and slippage estimation under the hood so checkout feels as simple as Apple Pay:

1. **Merchant Mode — Local Fiat Invoicing**
   - Price any item in 9 live currencies (`EUR`, `USD`, `GBP`, `JPY`, `CNY`, `PHP`, `SGD`, `CAD`, `BRL`) using real-time **CoinGecko FX** (`/api/v3/simple/price`).
   - Generates a shareable checkout URL (`/?amount=42&currency=EUR&item=...&merchant=...`).
2. **Customer Mode — Pay with Any Solana Token**
   - Pick `SOL`, `USDC`, `BONK`, `JUP`, `RAY`, `WIF`, or paste **any arbitrary Solana SPL mint**.
   - Optional **Live Solana Wallet Scanner** reads mainnet SPL balances via RPC and prices every token via CoinGecko to highlight one-tap payable tokens.
3. **Under-the-Hood Liquidity Safety Guard**
   - Queries live CoinGecko Solana pool reserves (`/networks/solana/tokens/{mint}?include=top_pools`) and estimates price impact before you pay.
   - Displays a plain-English green (`INSTANT`), amber (`CAUTION`), or red (`LOW_LIQUIDITY`) safety badge with zero DeFi jargon.
4. **Standards-Compliant Solana Pay QR + Jupiter Swap Settlement**
   - Dynamically generates a scannable **Solana Pay SVG QR code** (`solana:<merchant>?amount=...&spl-token=...`) + 1-click Phantom / Jupiter swap-to-USDC settlement flow.

---

## Quickstart

```bash
cp .env.example .env
uv sync --extra dev
uv run pytest -v
uv run uvicorn geckopay.app:app --host 127.0.0.1 --port 8083
```

Open `http://127.0.0.1:8083`.

## Data Attribution & License

- **100% Live Data**: Zero mock FX rates, zero hardcoded token prices.
- **Data provided by [CoinGecko](https://www.coingecko.com/en/api)**.
- MIT License (`LICENSE`).
