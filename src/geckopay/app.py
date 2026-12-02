"""FastAPI application for GeckoPay (Superteam CoinGecko Track 4: Consumer Apps)."""
from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .engine import GeckoPayEngine

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
DEFAULT_MERCHANT = "vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36NKPTg"

app = FastAPI(
    title="GeckoPay — Pay with Any Solana Token",
    description="Fiat-priced Solana Pay consumer checkout powered by live CoinGecko FX & Onchain Liquidity Guard",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)

engine = GeckoPayEngine()


@app.get("/", include_in_schema=False)
async def serve_ui() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "service": "geckopay-solana",
        "data_tier": engine.data_tier,
    }


@app.get("/api/rates")
async def fiat_rates():
    try:
        return await engine.get_fiat_rates()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/quote")
async def checkout_quote(
    fiat_amount: float = Query(42.0, gt=0.0, le=1_000_000.0),
    fiat_currency: str = Query("EUR"),
    pay_token: str = Query("SOL"),
    merchant_wallet: str = Query(DEFAULT_MERCHANT),
    item_name: str = Query("Specialty Coffee & Pastry"),
):
    try:
        return await engine.build_quote(
            fiat_amount=fiat_amount,
            fiat_currency=fiat_currency,
            pay_token=pay_token,
            merchant_wallet=merchant_wallet,
            item_name=item_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko checkout quote error: {exc}") from exc


@app.get("/api/wallet-options/{wallet}")
async def wallet_options(wallet: str, bill_usd: float = Query(45.0, gt=0.0)):
    try:
        return await engine.scan_wallet_options(wallet, bill_usd)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Solana RPC / CoinGecko wallet error: {exc}") from exc
