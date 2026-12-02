"""Unit & live integration tests for GeckoPay (CoinGecko Track 4: Consumer Apps)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from fastapi.testclient import TestClient

from geckopay.app import app
from geckopay.engine import make_qr_svg


def test_qr_svg_generation():
    svg = make_qr_svg("solana:vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36NKPTg?amount=0.5")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")


def test_live_fiat_rates_and_pay_with_any_token_checkout():
    c = TestClient(app)

    h = c.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # 1. Live CoinGecko multi-fiat FX rates
    r = c.get("/api/rates")
    assert r.status_code == 200
    rates = r.json()
    assert rates["sol_usd"] > 0
    assert rates["fiat_per_usd"]["EUR"] > 0
    assert rates["fiat_per_usd"]["JPY"] > 50

    # 2. Live EUR -> BONK Solana Pay checkout quote
    q = c.get("/api/quote?fiat_amount=42&fiat_currency=EUR&pay_token=BONK&item_name=Artisan+Latte")
    assert q.status_code == 200
    quote = q.json()
    assert quote["usdc_settlement_amount"] > 30.0
    assert quote["token_amount_due"] > 0
    assert quote["solana_pay_uri"].startswith("solana:")
    assert "spl-token=DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263" in quote["solana_pay_uri"]
    assert "<svg" in quote["qr_svg"]
    assert quote["safety_status"] in ("INSTANT", "CAUTION", "LOW_LIQUIDITY")

    # 3. Live JPY -> native SOL checkout quote (no spl-token param)
    q2 = c.get("/api/quote?fiat_amount=6800&fiat_currency=JPY&pay_token=SOL&item_name=Ramen+Set")
    assert q2.status_code == 200
    quote2 = q2.json()
    assert quote2["token_symbol"].upper() in ("SOL", "WSOL")
    assert "spl-token=" not in quote2["solana_pay_uri"]
