"""Pydantic models for GeckoPay (Superteam CoinGecko Track 4: Consumer Apps)."""
from __future__ import annotations

from pydantic import BaseModel


class FiatRatesResponse(BaseModel):
    generated_at_utc: str
    data_tier: str
    usdc_per_fiat: dict[str, float]
    fiat_per_usd: dict[str, float]
    sol_usd: float


class CheckoutQuote(BaseModel):
    generated_at_utc: str
    data_tier: str
    item_name: str
    merchant_wallet: str
    fiat_currency: str
    fiat_symbol: str
    fiat_amount: float
    usdc_settlement_amount: float
    fx_rate_display: str
    token_symbol: str
    token_name: str
    token_mint: str
    token_price_usd: float
    token_amount_due: float
    token_amount_formatted: str
    estimated_slippage_pct: float
    pool_liquidity_usd: float
    safety_status: str  # "INSTANT" | "CAUTION" | "LOW_LIQUIDITY"
    safety_headline: str
    safety_detail: str
    solana_pay_uri: str
    qr_svg: str
    jupiter_swap_url: str


class WalletTokenOption(BaseModel):
    symbol: str
    name: str
    mint: str
    balance: float
    price_usd: float
    value_usd: float
    can_cover_bill: bool
    shortfall_usd: float


class WalletScanResult(BaseModel):
    wallet: str
    bill_usd: float
    sol_balance: float
    options: list[WalletTokenOption]
