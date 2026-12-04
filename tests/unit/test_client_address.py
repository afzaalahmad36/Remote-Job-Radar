import pytest
from starlette.datastructures import Headers

from app.core.client_address import client_address

SECRET = "proxy-secret-for-tests-0123456789abcdef"
PEER = "10.0.0.5"


def headers(address: str | None, secret: str | None) -> Headers:
    sent = {"x-client-ip": address, "x-proxy-secret": secret}
    return Headers({name: value for name, value in sent.items() if value is not None})


@pytest.mark.parametrize(
    ("named", "used"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:DB8:0:0:0:0:0:1", "2001:db8::1"),  # one spelling per address
    ],
)
def test_the_web_server_may_name_the_visitor(named: str, used: str) -> None:
    assert client_address(PEER, headers(named, SECRET), SECRET) == used


@pytest.mark.parametrize("secret", [None, "", "wrong-secret", SECRET[:-1], SECRET + "x", "\xff"])
def test_without_the_right_secret_the_name_is_ignored(secret: str | None) -> None:
    assert client_address(PEER, headers("203.0.113.7", secret), SECRET) == PEER


@pytest.mark.parametrize("given", [None, "", "anything"])
def test_with_no_secret_configured_nobody_is_believed(given: str | None) -> None:
    assert client_address(PEER, headers("203.0.113.7", given), "") == PEER


@pytest.mark.parametrize(
    "named", [None, "", "visitor", "203.0.113.7, 10.0.0.1", "203.0.113.7:443", "9" * 5000]
)
def test_something_that_is_no_address_is_ignored(named: str | None) -> None:
    assert client_address(PEER, headers(named, SECRET), SECRET) == PEER
