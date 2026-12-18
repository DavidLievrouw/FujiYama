"""The ALTCHA proof of work that protects the contact form (plan R61).

The browser solves a signed challenge that is bound to the form's own nonce, so one solution belongs to exactly one
form. Replays of the same form are already handled by the submission key (R48); a solution can never be moved to
another form. Nothing is stored and nothing is logged.
"""

import enum
import time

from altcha import Payload, create_challenge, verify_solution
from django.conf import settings

ALGORITHM = "PBKDF2/SHA-256"
CHALLENGE_LIFETIME = 20 * 60
MAX_PAYLOAD_LENGTH = 8192


class Verdict(enum.Enum):
    OK = "ok"
    MISSING = "missing"
    REJECTED = "rejected"


def issue_challenge(form_key: str) -> dict:
    challenge = create_challenge(
        ALGORITHM,
        settings.ALTCHA_COST,
        expires_at=int(time.time()) + CHALLENGE_LIFETIME,
        data={"nonce": form_key},
        hmac_secret=settings.ALTCHA_HMAC_KEY,
    )
    return challenge.to_dict()


def check_solution(payload: str, form_key: str) -> Verdict:
    """Accept a solution only when it is correctly signed, unexpired, solved, and issued for this form."""
    if not payload:
        return Verdict.MISSING
    if len(payload) > MAX_PAYLOAD_LENGTH:
        return Verdict.REJECTED
    result = verify_solution(payload, settings.ALTCHA_HMAC_KEY)
    if not result.verified:
        return Verdict.REJECTED
    parameters = Payload.from_base64(payload).challenge.parameters
    if parameters.algorithm != ALGORITHM or not isinstance(parameters.data, dict):
        return Verdict.REJECTED
    if parameters.data.get("nonce") != form_key:
        return Verdict.REJECTED
    return Verdict.OK
