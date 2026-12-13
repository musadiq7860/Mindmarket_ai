import asyncio
import ipaddress
import logging
import socket
import time

import httpcore
import httpx
from httpcore._backends.anyio import AnyIOBackend

logger = logging.getLogger(__name__)


class KrakenDnsFallbackBackend(httpcore.AsyncNetworkBackend):
    def __init__(
        self,
        *,
        hostname: str,
        resolver_url: str,
        timeout_seconds: float,
    ) -> None:
        self._hostname = hostname.casefold()
        self._resolver_url = resolver_url
        self._timeout_seconds = timeout_seconds
        self._backend = AnyIOBackend()
        self._cached_addresses: list[str] = []
        self._cache_expires_at = 0.0
        self._cache_lock = asyncio.Lock()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        try:
            return await self._backend.connect_tcp(
                host,
                port,
                timeout,
                local_address,
                socket_options,
            )
        except httpcore.ConnectError as error:
            if (
                host.casefold() != self._hostname
                or not _is_name_resolution_error(error)
            ):
                raise

            logger.warning(
                "Name resolution failed for %s; resolving through the configured "
                "DNS-over-HTTPS service",
                self._hostname,
            )
            addresses = await self._resolve_addresses()
            last_error = error
            for address in addresses:
                try:
                    return await self._backend.connect_tcp(
                        address,
                        port,
                        timeout,
                        local_address,
                        socket_options,
                    )
                except (httpcore.ConnectError, httpcore.ConnectTimeout) as connection_error:
                    last_error = connection_error
            raise last_error from error

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._backend.connect_unix_socket(path, timeout, socket_options)

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)

    async def _resolve_addresses(self) -> list[str]:
        async with self._cache_lock:
            if time.monotonic() < self._cache_expires_at:
                return self._cached_addresses

            try:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                    response = await client.get(
                        self._resolver_url,
                        params={"name": self._hostname, "type": "A"},
                        headers={"accept": "application/dns-json"},
                    )
                    response.raise_for_status()
                    payload = response.json()
            except (httpx.HTTPError, ValueError) as error:
                raise httpcore.ConnectError(
                    f"DNS-over-HTTPS lookup failed for {self._hostname}"
                ) from error

            if not isinstance(payload, dict) or payload.get("Status") != 0:
                raise httpcore.ConnectError(
                    f"DNS-over-HTTPS returned no successful answer for {self._hostname}"
                )

            answers = payload.get("Answer", [])
            if not isinstance(answers, list):
                raise httpcore.ConnectError(
                    f"DNS-over-HTTPS returned malformed answers for {self._hostname}"
                )

            addresses: list[str] = []
            ttls: list[int] = []
            for answer in answers:
                if not isinstance(answer, dict) or answer.get("type") != 1:
                    continue
                try:
                    address = ipaddress.IPv4Address(answer.get("data", ""))
                except (ipaddress.AddressValueError, TypeError):
                    continue
                if not address.is_global:
                    continue
                addresses.append(str(address))
                ttl = answer.get("TTL")
                if isinstance(ttl, int) and ttl > 0:
                    ttls.append(ttl)

            if not addresses:
                raise httpcore.ConnectError(
                    f"DNS-over-HTTPS returned no public IPv4 addresses for {self._hostname}"
                )

            self._cached_addresses = addresses
            self._cache_expires_at = time.monotonic() + min(ttls, default=60)
            return addresses


def _is_name_resolution_error(error: BaseException) -> bool:
    current: BaseException | None = error
    while current is not None:
        if isinstance(current, socket.gaierror):
            return True
        current = current.__cause__
    return False
