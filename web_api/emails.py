"""Validate and normalize the emails that users send."""

from disposable_email_domains import blocklist
from email_validator import validate_email

# Whether uploads also check in the DNS that the email's domain can receive mail.
# The tests turn it off, so they don't need the network.
CHECK_DOMAIN = True


def normalize_email(email: str, check_domain: bool) -> str:
    """Return the single form under which an email is saved and searched.

    Raises ValueError, with a message for the user, if the email is malformed or
    disposable. With check_domain, also if its domain can't receive mail.
    """
    # Raises EmailNotValidError, which is a ValueError
    result = validate_email(email, check_deliverability=check_domain)
    if result.ascii_domain.lower() in blocklist:
        raise ValueError(f"Disposable email addresses are not allowed ({result.domain}).")
    return result.normalized.lower()
