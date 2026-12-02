"""
GeckoPay Checkout Engine — Live CoinGecko FX + Solana Onchain Liquidity Guard + Solana Pay QR.

All complex pricing, FX conversion, pool depth safety checks, and slippage math happen under the hood
so everyday shoppers see a single, clean, plain-English payment screen.
"""
from __future__ import annotations

import asyncio
import io
import os
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
import segno

from .models import CheckoutQuote, FiatRatesResponse, WalletScanResult, WalletTokenOption

USER_AGENT = "GeckoPay-Solana/1.0 (Superteam CoinGecko Consumer Apps)"

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL_MINT = "So11111111111111111111111111111111111111112"

FIAT_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "CNY": "¥",
    "PHP": "₱",
    "SGD": "S$",
    "CAD": "C$",
    "BRL": "R$",
}

POPULAR_TOKENS: dict[str, tuple[str, str]] = {
    "SOL": (WSOL_MINT, "Solana"),
    "USDC": (USDC_MINT, "USD Coin"),
    "JUP": ("JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "Jupiter"),
    "BONK": ("DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "Bonk"),
    "WIF": ("EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm", "dogwifhat"),
    "RAY": ("4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", "Raydium"),
    "PYTH": ("HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3", "Pyth Network"),
    "JTO": ("jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", "Jito"),
}

MINT_TO_SYMBOL = {v[0]: k for k, v in POPULAR_TOKENS.items()}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sf(v: Any, default: float = 0.0) -> float:
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def format_token_amount(amount: float) -> str:
    if amount >= 10_000:
        return f"{amount:,.0f}"
    if amount >= 100:
        return f"{amount:,.2f}"
    if amount >= 1:
        return f"{amount:,.4f}"
    return f"{amount:.6f}"


def make_qr_svg(uri: str) -> str:
    qr = segno.make(uri, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=5, border=2, dark="#0f172a", light="#ffffff")
    return buf.getvalue().decode("utf-8")


class GeckoPayEngine:
    def __init__(self) -> None:
        self.pro_key = os.getenv("COINGECKO_PRO_API_KEY", "").strip()
        self.demo_key = os.getenv("COINGECKO_DEMO_API_KEY", "").strip()
        self.rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com").strip()
        self.cg_base = "https://pro-api.coingecko.com/api/v3" if self.pro_key else "https://api.coingecko.com/api/v3"
        self.onchain_base = (
            "https://pro-api.coingecko.com/api/v3/onchain"
            if self.pro_key
            else "https://api.geckoterminal.com/api/v2"
        )
        self._cache: dict[str, tuple[float, Any]] = {}
        self._ttl = 120.0
        self._sem = asyncio.Semaphore(3 if self.pro_key else 1)
        self._min_gap = 0.05 if self.pro_key else 0.70
        self._last_ts = 0.0

    @property
    def data_tier(self) -> str:
        return "coingecko_pro" if self.pro_key else "coingecko_live_free"

    def _headers(self, for_cg: bool = False) -> dict[str, str]:
        h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.pro_key:
            h["x-cg-pro-api-key"] = self.pro_key
        elif for_cg and self.demo_key:
            h["x-cg-demo-api-key"] = self.demo_key
        return h

    async def _fetch_json(self, url: str, *, for_cg: bool = False) -> Any:
        now = time.monotonic()
        if url in self._cache:
            ts, data = self._cache[url]
            if now - ts < self._ttl:
                return data
        async with self._sem:
            if url in self._cache:
                ts, data = self._cache[url]
                if time.monotonic() - ts < self._ttl:
                    return data
            last_err: Exception | None = None
            for attempt in range(4):
                gap = self._min_gap - (time.monotonic() - self._last_ts)
                if gap > 0:
                    await asyncio.sleep(gap)
                self._last_ts = time.monotonic()
                try:
                    async with httpx.AsyncClient(timeout=20.0) as client:
                        resp = await client.get(url, headers=self._headers(for_cg=for_cg))
                        if resp.status_code == 429:
                            await asyncio.sleep(1.5 * (attempt + 1))
                            continue
                        resp.raise_for_status()
                        payload = resp.json()
                        self._cache[url] = (time.monotonic(), payload)
                        return payload
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.8 * (attempt + 1))
            if url in self._cache:
                return self._cache[url][1]
            raise RuntimeError(f"CoinGecko upstream error: {last_err}")

    async def get_fiat_rates(self) -> FiatRatesResponse:
        vs = ",".join(k.lower() for k in FIAT_SYMBOLS)
        url = f"{self.cg_base}/simple/price?ids=usd-coin,solana&vs_currencies={vs}"
        raw = await self._fetch_json(url, for_cg=True)
        usdc_map = raw.get("usd-coin") or {}
        sol_map = raw.get("solana") or {}

        fiat_per_usd: dict[str, float] = {}
        usdc_per_fiat: dict[str, float] = {}
        for code in FIAT_SYMBOLS:
            rate = _sf(usdc_map.get(code.lower()), 1.0 if code == "USD" else 0.0)
            if rate > 0:
                fiat_per_usd[code] = round(rate, 4)
                usdc_per_fiat[code] = round(1.0 / rate, 6)
        if "USD" not in fiat_per_usd:
            fiat_per_usd["USD"] = 1.0
            usdc_per_fiat["USD"] = 1.0

        return FiatRatesResponse(
            generated_at_utc=utc_now(),
            data_tier=self.data_tier,
            usdc_per_fiat=usdc_per_fiat,
            fiat_per_usd=fiat_per_usd,
            sol_usd=_sf(sol_map.get("usd"), 0.0),
        )

    async def _fetch_solana_token(self, token_query: str) -> tuple[str, str, str, float, float]:
        """Return (symbol, name, mint, price_usd, top_pool_reserve_usd) from live CoinGecko Solana data."""
        q = token_query.strip()
        upper = q.upper()
        if upper in POPULAR_TOKENS:
            mint, fallback_name = POPULAR_TOKENS[upper]
            if upper == "USDC":
                return "USDC", "USD Coin", USDC_MINT, 1.0, 50_000_000.0
        elif len(q) >= 30 and " " not in q:
            mint, fallback_name = q, "Solana Token"
        else:
            # Resolve via CoinGecko Solana pool search
            sr = await self._fetch_json(
                f"{self.onchain_base}/search/pools?query={httpx.URL('').copy_with(params={'q': q}).params['q']}&network=solana"
            )
            rows = sr.get("data") or []
            if not rows:
                raise ValueError(f"Token '{token_query}' not found on Solana.")
            first = rows[0]
            rel = first.get("relationships") or {}
            base_id = ((rel.get("base_token") or {}).get("data") or {}).get("id") or ""
            mint = base_id.split("_", 1)[1] if "_" in base_id else base_id
            fallback_name = ((first.get("attributes") or {}).get("name") or q).split("/")[0].strip()

        raw = await self._fetch_json(f"{self.onchain_base}/networks/solana/tokens/{mint}?include=top_pools")
        data = raw.get("data") or {}
        attr = data.get("attributes") or {}
        symbol = (attr.get("symbol") or upper or "TOKEN").strip()
        name = (attr.get("name") or fallback_name).strip()
        price_usd = _sf(attr.get("price_usd"))

        # Inspect top pools included in response for real liquidity depth
        top_reserve = 0.0
        for inc in raw.get("included") or []:
            if inc.get("type") == "pool":
                r_usd = _sf((inc.get("attributes") or {}).get("reserve_in_usd"))
                if r_usd > top_reserve:
                    top_reserve = r_usd
        if top_reserve == 0.0:
            top_reserve = _sf(attr.get("total_reserve_in_usd"))

        if price_usd <= 0:
            raise ValueError(f"Live USD price unavailable for token '{token_query}'.")
        return symbol, name, mint, price_usd, top_reserve

    async def build_quote(
        self,
        *,
        fiat_amount: float,
        fiat_currency: str,
        pay_token: str,
        merchant_wallet: str,
        item_name: str,
    ) -> CheckoutQuote:
        code = fiat_currency.strip().upper()
        if code not in FIAT_SYMBOLS:
            raise ValueError(f"Unsupported fiat currency '{code}'. Supported: {', '.join(FIAT_SYMBOLS)}")

        rates = await self.get_fiat_rates()
        fiat_per_usd = rates.fiat_per_usd.get(code)
        if not fiat_per_usd or fiat_per_usd <= 0:
            raise ValueError(f"Live FX rate unavailable for {code}.")

        usdc_amount = round(fiat_amount / fiat_per_usd, 2)
        sym, name, mint, tok_price, pool_liq = await self._fetch_solana_token(pay_token)

        # Under-the-hood AMM slippage guard (0% for direct USDC settlement)
        if mint == USDC_MINT:
            slippage_pct = 0.0
        else:
            denom = max(pool_liq, 100.0)
            slippage_pct = round(min(25.0, (usdc_amount / denom) * 100.0 + 0.05), 3)

        # Include small slippage buffer so merchant receives exact USDC amount
        effective_usd = usdc_amount * (1.0 + slippage_pct / 100.0)
        token_qty = effective_usd / tok_price

        if mint == USDC_MINT:
            status = "INSTANT"
            headline = "Direct USDC Settlement · Zero Swap Slippage"
            detail = "Merchant receives exact USDC instantly via Solana Pay."
        elif slippage_pct < 0.8 and pool_liq >= 50_000:
            status = "INSTANT"
            headline = f"Safe & Liquid · {slippage_pct:.2f}% Est. Swap Impact"
            detail = f"Deep Solana liquidity (${pool_liq/1e6:.2f}M pool) easily converts {sym} to {usdc_amount:,.2f} USDC."
        elif slippage_pct < 3.0 and pool_liq >= 10_000:
            status = "CAUTION"
            headline = f"Moderate Slippage · {slippage_pct:.2f}% Price Impact"
            detail = f"Pool depth (${pool_liq:,.0f}) can process this payment, though SOL or USDC will save fees."
        else:
            status = "LOW_LIQUIDITY"
            headline = f"Thin Liquidity Warning · {slippage_pct:.2f}% Impact"
            detail = f"Pool depth (${pool_liq:,.0f}) is thin relative to this bill. Paying in SOL or USDC is recommended."

        # Build standards-compliant Solana Pay URI
        # Native SOL omits spl-token; SPL tokens include spl-token=<mint>
        params: dict[str, str] = {
            "amount": f"{token_qty:.6f}".rstrip("0").rstrip("."),
            "label": "GeckoPay Merchant",
            "message": f"{item_name} ({FIAT_SYMBOLS[code]}{fiat_amount:,.2f} {code} -> {usdc_amount:,.2f} USDC)",
        }
        if mint != WSOL_MINT:
            params["spl-token"] = mint
        sol_pay_uri = f"solana:{merchant_wallet.strip()}?{urlencode(params)}"
        qr_svg = make_qr_svg(sol_pay_uri)

        jup_url = (
            f"https://jup.ag/swap/{mint}-{USDC_MINT}"
            if mint != USDC_MINT
            else f"https://solscan.io/account/{merchant_wallet.strip()}"
        )

        fx_display = (
            f"1 USD = {fiat_per_usd:,.2f} {code} · 1 {sym} = ${tok_price:,.6f}"
            if tok_price < 0.01
            else f"1 USD = {fiat_per_usd:,.2f} {code} · 1 {sym} = ${tok_price:,.4f}"
        )

        return CheckoutQuote(
            generated_at_utc=utc_now(),
            data_tier=self.data_tier,
            item_name=item_name,
            merchant_wallet=merchant_wallet.strip(),
            fiat_currency=code,
            fiat_symbol=FIAT_SYMBOLS[code],
            fiat_amount=fiat_amount,
            usdc_settlement_amount=usdc_amount,
            fx_rate_display=fx_display,
            token_symbol=sym,
            token_name=name,
            token_mint=mint,
            token_price_usd=tok_price,
            token_amount_due=token_qty,
            token_amount_formatted=format_token_amount(token_qty),
            estimated_slippage_pct=slippage_pct,
            pool_liquidity_usd=pool_liq,
            safety_status=status,
            safety_headline=headline,
            safety_detail=detail,
            solana_pay_uri=sol_pay_uri,
            qr_svg=qr_svg,
            jupiter_swap_url=jup_url,
        )

    async def scan_wallet_options(self, wallet: str, bill_usd: float) -> WalletScanResult:
        """Read live Solana mainnet balances (SOL + SPL tokens) and price them with CoinGecko."""
        w = wallet.strip()
        async with httpx.AsyncClient(timeout=18.0) as client:
            bal_resp = await client.post(
                self.rpc_url,
                json={"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [w]},
            )
            bal_resp.raise_for_status()
            lamports = ((bal_resp.json().get("result") or {}).get("value")) or 0
            sol_bal = lamports / 1e9

            tok_resp = await client.post(
                self.rpc_url,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "getTokenAccountsByOwner",
                    "params": [
                        w,
                        {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
                        {"encoding": "jsonParsed"},
                    ],
                },
            )
            tok_resp.raise_for_status()
            accounts = ((tok_resp.json().get("result") or {}).get("value")) or []

        holdings: dict[str, float] = {}
        for acc in accounts:
            info = (((acc.get("account") or {}).get("data") or {}).get("parsed") or {}).get("info") or {}
            mint = info.get("mint") or ""
            amt = _sf(((info.get("tokenAmount") or {}).get("uiAmount")))
            if mint and amt > 0:
                holdings[mint] = holdings.get(mint, 0.0) + amt

        rates = await self.get_fiat_rates()
        options: list[WalletTokenOption] = []
        sol_val = round(sol_bal * rates.sol_usd, 2)
        options.append(
            WalletTokenOption(
                symbol="SOL",
                name="Solana",
                mint=WSOL_MINT,
                balance=round(sol_bal, 5),
                price_usd=rates.sol_usd,
                value_usd=sol_val,
                can_cover_bill=sol_val >= bill_usd,
                shortfall_usd=round(max(0.0, bill_usd - sol_val), 2),
            )
        )

        # Price known SPL holdings + top 4 other non-zero SPL mints via CoinGecko
        mints_to_check = [m for m in holdings if m in MINT_TO_SYMBOL] + [
            m for m in holdings if m not in MINT_TO_SYMBOL
        ][:4]
        for mint in mints_to_check[:6]:
            bal = holdings[mint]
            if mint == USDC_MINT:
                val = round(bal, 2)
                options.append(
                    WalletTokenOption(
                        symbol="USDC",
                        name="USD Coin",
                        mint=mint,
                        balance=round(bal, 4),
                        price_usd=1.0,
                        value_usd=val,
                        can_cover_bill=val >= bill_usd,
                        shortfall_usd=round(max(0.0, bill_usd - val), 2),
                    )
                )
                continue
            try:
                sym, name, _, px, _ = await self._fetch_solana_token(mint)
                val = round(bal * px, 2)
                options.append(
                    WalletTokenOption(
                        symbol=sym,
                        name=name,
                        mint=mint,
                        balance=round(bal, 4),
                        price_usd=px,
                        value_usd=val,
                        can_cover_bill=val >= bill_usd,
                        shortfall_usd=round(max(0.0, bill_usd - val), 2),
                    )
                )
            except Exception:
                continue

        options.sort(key=lambda o: (o.can_cover_bill, o.value_usd), reverse=True)
        return WalletScanResult(wallet=w, bill_usd=bill_usd, sol_balance=round(sol_bal, 5), options=options)
