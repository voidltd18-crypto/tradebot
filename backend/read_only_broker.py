"""Broker transport for the original TradeBot dashboard in display-only mode."""

from alpaca.trading.client import TradingClient
from decimal import Decimal, InvalidOperation


class ReadOnlyTradingClient(TradingClient):
    def _request(self, method, *args, **kwargs):
        if method.upper() != "GET":
            raise RuntimeError("TradeBot is read-only. Broker orders are disabled.")
        return super()._request(method, *args, **kwargs)


class StockTrialTradingClient(TradingClient):
    """Allow only the stock order shapes used by the automated trial."""

    def _request(self, method, path, data=None, base_url=None, api_version=None):
        if method.upper() == "GET":
            return super()._request(method, path, data, base_url, api_version)
        if method.upper() != "POST" or path != "/orders" or base_url is not None or api_version is not None:
            raise RuntimeError("Stock trial only permits submitting stock orders.")
        if not isinstance(data, dict) or data.get("time_in_force") != "day" or data.get("extended_hours"):
            raise RuntimeError("Stock trial requires a regular-session day order.")
        order_id = str(data.get("client_order_id") or "")
        buy = (data.get("side") == "buy" and data.get("type") == "market"
               and order_id.startswith("tradebot-stock-") and data.get("qty") is None)
        sell = (data.get("side") == "sell" and data.get("type") == "limit"
                and order_id.startswith("tradebot-exit-") and data.get("notional") is None)
        if not (buy or sell) or data.get("order_class") not in (None, "", "simple"):
            raise RuntimeError("Stock trial rejected an unsupported order.")
        try:
            amounts = [Decimal(str(data[field])) for field in (("notional",) if buy else ("qty", "limit_price"))]
        except (InvalidOperation, KeyError) as exc:
            raise RuntimeError("Stock trial rejected an invalid order amount.") from exc
        if any(not amount.is_finite() or amount <= 0 for amount in amounts):
            raise RuntimeError("Stock trial rejected an invalid order amount.")
        asset = self.get_asset(data["symbol"])
        if getattr(asset.asset_class, "value", asset.asset_class) != "us_equity" or not asset.tradable:
            raise RuntimeError("Stock trial requires a tradable US equity.")
        return super()._request(method, path, data, base_url, api_version)
