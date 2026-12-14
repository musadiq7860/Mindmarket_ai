import hashlib
import hmac
import time
from decimal import Decimal
from typing import Literal
from urllib.parse import urlencode

import httpx

from backend.app.market_data.binance import ProviderError

BINANCE_FUTURES_TESTNET_BASE_URL = "https://demo-fapi.binance.com"
TESTNET_SYMBOL = "BTCUSDT"
TESTNET_MAX_ORDER_NOTIONAL_USDT = Decimal("250")


class BinanceUsdMFuturesTestnetClient:
    def __init__(
        self,
        *,
        api_key: str,
        api_secret: str,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._api_key = api_key
        self._api_secret = api_secret
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    async def place_limit_order(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        quantity: Decimal,
        price: Decimal,
    ) -> dict[str, str | int]:
        if not quantity.is_finite() or quantity <= 0:
            raise ValueError("Testnet order quantity must be finite and positive.")
        if not price.is_finite() or price <= 0:
            raise ValueError("Testnet order price must be finite and positive.")
        if quantity * price > TESTNET_MAX_ORDER_NOTIONAL_USDT:
            raise ValueError(
                "Testnet limit orders are capped at "
                f"{TESTNET_MAX_ORDER_NOTIONAL_USDT} USDT notional."
            )

        payload = await self._signed_request(
            "POST",
            "/fapi/v1/order",
            [
                ("symbol", symbol.upper()),
                ("side", side),
                ("type", "LIMIT"),
                ("timeInForce", "GTC"),
                ("quantity", format(quantity, "f")),
                ("price", format(price, "f")),
            ],
        )
        return _parse_order(payload)

    async def cancel_order(
        self,
        *,
        symbol: str,
        order_id: int,
    ) -> dict[str, str | int]:
        if order_id <= 0:
            raise ValueError("Testnet order id must be positive.")
        payload = await self._signed_request(
            "DELETE",
            "/fapi/v1/order",
            [
                ("symbol", symbol.upper()),
                ("orderId", str(order_id)),
            ],
        )
        return _parse_order(payload)

    async def _signed_request(
        self,
        method: Literal["POST", "DELETE"],
        path: str,
        parameters: list[tuple[str, str]],
    ) -> dict[str, object]:
        signed_parameters = [
            *parameters,
            ("recvWindow", "5000"),
            ("timestamp", str(int(time.time() * 1000))),
        ]
        encoded_parameters = urlencode(signed_parameters)
        signature = hmac.new(
            self._api_secret.encode("utf-8"),
            encoded_parameters.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        body = f"{encoded_parameters}&signature={signature}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = await client.request(
                    method,
                    f"{BINANCE_FUTURES_TESTNET_BASE_URL}{path}",
                    content=body,
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "X-MBX-APIKEY": self._api_key,
                    },
                )
        except httpx.HTTPError as error:
            raise ProviderError(f"Binance Futures Testnet request failed: {error}") from error

        try:
            payload = response.json()
        except ValueError as error:
            raise ProviderError("Binance Futures Testnet returned invalid JSON.") from error
        if response.status_code >= 400:
            if isinstance(payload, dict):
                code = payload.get("code", "unknown")
                message = payload.get("msg", "request rejected")
                raise ProviderError(
                    f"Binance Futures Testnet rejected the request ({code}): {message}"
                )
            raise ProviderError(
                f"Binance Futures Testnet returned HTTP {response.status_code}."
            )
        if not isinstance(payload, dict):
            raise ProviderError("Binance Futures Testnet returned an unexpected order response.")
        return payload


def _parse_order(payload: dict[str, object]) -> dict[str, str | int]:
    try:
        order_id = int(payload["orderId"])
        symbol = str(payload["symbol"])
        side = str(payload["side"])
        status = str(payload["status"])
        order_type = str(payload["type"])
        quantity = str(payload["origQty"])
        price = str(payload["price"])
        client_order_id = str(payload["clientOrderId"])
    except (KeyError, TypeError, ValueError) as error:
        raise ProviderError(
            "Binance Futures Testnet returned an incomplete order response."
        ) from error
    return {
        "order_id": order_id,
        "client_order_id": client_order_id,
        "symbol": symbol,
        "side": side,
        "status": status,
        "order_type": order_type,
        "quantity": quantity,
        "price": price,
    }
