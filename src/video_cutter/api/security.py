"""Security utilities: SSRF-safe URL validation and optional API key auth."""

from __future__ import annotations

import hmac
import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import Header, HTTPException, Request, status

_CLOUD_METADATA_NETWORKS = (
    ipaddress.ip_network("169.254.0.0/16"),  # AWS/GCP/Azure link-local metadata
    ipaddress.ip_network("100.64.0.0/10"),  # CGNAT / Aliyun metadata (100.100.100.200)
)


def _is_blocked_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    if isinstance(ip, ipaddress.IPv4Address):
        for net in _CLOUD_METADATA_NETWORKS:
            if ip in net:
                return True
    return False


def validate_target_url(
    url: str,
    *,
    field_name: str,
    allow_local_paths: bool = False,
    allow_private_network: bool = False,
) -> None:
    """Validate an input video URL or callback URL against SSRF and LFI risks."""
    value = (url or "").strip()
    if not value:
        raise ValueError(f"{field_name} must not be empty.")

    parsed = urlparse(value)
    if parsed.scheme in {"http", "https"}:
        hostname = parsed.hostname
        if not hostname:
            raise ValueError(f"{field_name} is missing a valid hostname.")

        if not allow_private_network:
            # First check direct IP literals
            try:
                if _is_blocked_ip(hostname):
                    raise ValueError(
                        f"{field_name} points to a private or reserved network address."
                    )
                return
            except ValueError as exc:
                if "private or reserved" in str(exc):
                    raise

            # Resolve DNS and verify all resolved addresses
            try:
                infos = socket.getaddrinfo(
                    hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
                )
            except socket.gaierror as exc:
                raise ValueError(
                    f"Could not resolve hostname for {field_name}: {hostname}"
                ) from exc

            for info in infos:
                resolved_ip = info[4][0]
                if _is_blocked_ip(resolved_ip):
                    raise ValueError(
                        f"{field_name} resolved to a private or reserved address ({resolved_ip})."
                    )
        return

    if parsed.scheme == "" and allow_local_paths:
        return

    raise ValueError(
        f"Unsupported scheme for {field_name}: only http/https URLs are permitted"
        + (" (or local paths when ALLOW_LOCAL_PATHS=true)." if not allow_local_paths else ".")
    )


async def verify_api_key(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> None:
    """Enforce Bearer / X-API-Key authentication when ``API_KEY`` is configured."""
    settings = getattr(request.app.state, "settings", None)
    expected_key: str | None = settings.api_key if settings else None
    if not expected_key:
        return

    provided_key: str | None = None
    if x_api_key:
        provided_key = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        provided_key = authorization[7:].strip()

    if not provided_key or not hmac.compare_digest(provided_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
