"""What an email may be: one plain address, one-line subject, and a body that hides in `repr`."""

import pytest

from app.email.base import EmailError, EmailMessage, FailureKind, Purpose, is_plain_address

OK = {"to": "ann@example.com", "subject": "Hello", "body": "Hi.\n", "purpose": Purpose.TEST}


@pytest.mark.parametrize(
    "address",
    ["ann@example.com", "a.b+tag@sub.example.co.uk", "x_y@example.org", "o'brien@example.ie"],
)
def test_a_plain_address_is_accepted(address: str) -> None:
    assert is_plain_address(address)


@pytest.mark.parametrize(
    "address",
    [
        "",
        "ann",  # no @
        "@example.com",  # no local part
        "ann@example",  # no dot in the domain
        "ann@.example.com",
        "Ann <ann@example.com>",  # a display name
        "ann@example.com, bob@example.com",  # two recipients
        "ann@example.com;bob@example.com",
        "ann@example.com\r\nBcc: eve@example.com",  # a header injected after the address
        "ann@example.com\nBcc: eve@example.com",
        "ann example@example.com",  # a space
        '"ann"@example.com',  # a quoted local part
        "ann@exämple.com",  # not ASCII: the address is sent in the clear as it is
        "ann@example.com\x00",
        "a" * 320 + "@example.com",
    ],
)
def test_anything_that_is_not_one_plain_address_is_refused(address: str) -> None:
    assert not is_plain_address(address)
    with pytest.raises(ValueError, match="one plain email address"):
        EmailMessage(**{**OK, "to": address})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("subject", ""),
        ("subject", "x" * 201),
        ("subject", "Hello\r\nBcc: eve@example.com"),  # a header injected through the subject
        ("subject", "Hello\nworld"),
        ("subject", "Hello\x07"),
        ("body", ""),
        ("body", "x" * 10_001),
        ("body", "a\x00b"),
    ],
)
def test_a_bad_subject_or_body_is_refused(field: str, value: str) -> None:
    with pytest.raises(ValueError):
        EmailMessage(**{**OK, field: value})  # type: ignore[arg-type]


def test_a_body_may_have_many_lines() -> None:
    assert EmailMessage(**{**OK, "body": "one\r\ntwo\nthree\n"}).body  # type: ignore[arg-type]


def test_repr_hides_the_address_and_the_body_which_may_hold_a_reset_link() -> None:
    message = EmailMessage(
        to="ann@example.com",
        subject="Reset",
        body="https://x.example/reset-password#token=SECRET-TOKEN",
        purpose=Purpose.RESET_PASSWORD,
    )

    shown = f"{message!r} {message} {[message]}"

    assert "ann@example.com" not in shown and "SECRET-TOKEN" not in shown
    assert "reset_password" in shown


def test_a_failure_carries_only_its_kind() -> None:
    error = EmailError(FailureKind.REJECTED)

    assert str(error) == "rejected" and error.kind is FailureKind.REJECTED
