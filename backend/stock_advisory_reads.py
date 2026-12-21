"""Short-lived read memoization exclusively for stock scan diagnostics.

The execution path never enters this scope. No broker writes are exposed by
the proxy, and validation still runs against every returned response.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

_scope = ContextVar("stock_advisory_reads", default=None)
MAX_AGE_SECONDS = 10


@contextmanager
def advisory_reads():
    if _scope.get() is not None:
        yield
        return
    token = _scope.set({})
    try:
        yield
    finally:
        _scope.reset(token)


@contextmanager
def execution_reads():
    """Always use fresh broker reads for execution, even if nested."""
    token = _scope.set(None)
    try:
        yield
    finally:
        _scope.reset(token)


def advisory_active():
    return _scope.get() is not None


def advisory_cached(key, fetch):
    cache = _scope.get()
    if cache is None:
        return fetch()
    now = monotonic()
    if key in cache:
        stamp, value = cache[key]
        if now - stamp <= MAX_AGE_SECONDS:
            return value
    value = fetch()  # Never cache failures.
    cache[key] = (now, value)
    return value


class _ReadBroker:
    def __init__(self, broker):
        self._broker = broker

    def get_account(self):
        return advisory_cached((id(self._broker), "account"), self._broker.get_account)

    def get_all_positions(self):
        return advisory_cached((id(self._broker), "positions"), self._broker.get_all_positions)

    def get(self, path, data):
        if path != "/orders" or data.get("status") != "open":
            raise ValueError("advisory broker supports open-order reads only")
        key = (id(self._broker), path, tuple(sorted(data.items())))
        return advisory_cached(key, lambda: self._broker.get(path, data=data))


def advisory_broker(broker):
    return _ReadBroker(broker) if advisory_active() else broker
