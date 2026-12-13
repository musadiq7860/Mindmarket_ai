import asyncio
import socket

import httpcore
import pytest

from backend.app.market_data.dns_fallback import KrakenDnsFallbackBackend


class FailingSystemDns:
    def __init__(self) -> None:
        self.hosts: list[str] = []

    async def connect_tcp(
        self,
        host,
        port,
        timeout=None,
        local_address=None,
        socket_options=None,
    ):
        self.hosts.append(host)
        if host != "104.16.14.28":
            raise httpcore.ConnectError("system DNS failed") from socket.gaierror(
                socket.EAI_NONAME,
                "name resolution failed",
            )
        return object()

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise NotImplementedError

    async def sleep(self, seconds):
        raise NotImplementedError


class ConnectionRefusedBackend(FailingSystemDns):
    async def connect_tcp(
        self,
        host,
        port,
        timeout=None,
        local_address=None,
        socket_options=None,
    ):
        self.hosts.append(host)
        raise httpcore.ConnectError("connection refused")


def test_kraken_dns_fallback_maps_only_after_system_resolution_fails(monkeypatch):
    backend = KrakenDnsFallbackBackend(
        hostname="api.kraken.com",
        resolver_url="https://cloudflare-dns.com/dns-query",
        timeout_seconds=2,
    )
    system_dns = FailingSystemDns()
    monkeypatch.setattr(backend, "_backend", system_dns)

    async def resolve_addresses():
        return ["104.16.14.28"]

    monkeypatch.setattr(backend, "_resolve_addresses", resolve_addresses)

    connection = asyncio.run(backend.connect_tcp("api.kraken.com", 443))

    assert connection is not None
    assert system_dns.hosts == ["api.kraken.com", "104.16.14.28"]


def test_kraken_dns_fallback_does_not_override_other_hosts(monkeypatch):
    backend = KrakenDnsFallbackBackend(
        hostname="api.kraken.com",
        resolver_url="https://cloudflare-dns.com/dns-query",
        timeout_seconds=2,
    )
    system_dns = FailingSystemDns()
    monkeypatch.setattr(backend, "_backend", system_dns)

    async def should_not_resolve():
        pytest.fail("DoH must not resolve non-Kraken hosts")

    monkeypatch.setattr(backend, "_resolve_addresses", should_not_resolve)

    with pytest.raises(httpcore.ConnectError, match="system DNS failed"):
        asyncio.run(backend.connect_tcp("other.example", 443))

    assert system_dns.hosts == ["other.example"]


def test_kraken_dns_fallback_does_not_mask_connection_refused(monkeypatch):
    backend = KrakenDnsFallbackBackend(
        hostname="api.kraken.com",
        resolver_url="https://cloudflare-dns.com/dns-query",
        timeout_seconds=2,
    )
    system_dns = ConnectionRefusedBackend()
    monkeypatch.setattr(backend, "_backend", system_dns)
    monkeypatch.setattr(
        backend,
        "_resolve_addresses",
        lambda: pytest.fail("DoH must not run when DNS resolved successfully"),
    )

    with pytest.raises(httpcore.ConnectError, match="connection refused"):
        asyncio.run(backend.connect_tcp("api.kraken.com", 443))

    assert system_dns.hosts == ["api.kraken.com"]
