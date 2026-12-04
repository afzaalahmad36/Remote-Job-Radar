"""Which address a request comes from, for the per-address limit on the auth endpoints.

The connection's own address is the only one nobody can make up. The web app's server calls the
API for every visitor, though, so it may name the visitor in a header, and proves it is the web
app with a secret both sides know. Anything else is ignored.
"""

import hmac
import ipaddress
from collections.abc import Mapping

CLIENT_ADDRESS_HEADER = "X-Client-IP"
PROXY_SECRET_HEADER = "X-Proxy-Secret"


def client_address(peer: str, headers: Mapping[str, str], shared_secret: str) -> str:
    """The visitor's address if the caller proved it knows `shared_secret` and named a real IP
    address; otherwise `peer`, the connection's own address. An empty secret trusts nobody."""
    given = headers.get(PROXY_SECRET_HEADER)
    if not shared_secret or given is None:
        return peer
    # Compared in constant time, as bytes: a header may hold any byte (Starlette reads latin-1).
    if not hmac.compare_digest(given.encode("latin-1"), shared_secret.encode()):
        return peer
    try:
        return str(ipaddress.ip_address(headers.get(CLIENT_ADDRESS_HEADER, "")))
    except ValueError:
        return peer
