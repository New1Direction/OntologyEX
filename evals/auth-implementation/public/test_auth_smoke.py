"""Public baseline behavior checks, suitable for all three independent tasks."""

from datetime import timedelta
import time
from uuid import uuid4

import jwt


def test_login_issues_usable_bearer(candidate):
    response = candidate.login_response()
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    payload = jwt.decode(
        body["access_token"], candidate.current_key, algorithms=["HS256"]
    )
    assert payload["sub"] == str(candidate.user.id)
    assert isinstance(payload["exp"], (int, float))
    assert candidate.access_response(body["access_token"]).status_code == 200


def test_access_expiration_and_signature_checks(candidate):
    expired = candidate.security.create_access_token(
        candidate.user.id, timedelta(minutes=-5)
    )
    invalid_signature = candidate.sign(
        candidate.claims(str(candidate.user.id)), key=candidate.unknown_key
    )
    future = candidate.sign(
        candidate.claims(str(candidate.user.id), nbf=time.time() + 3600)
    )
    for token in (expired, invalid_signature, future, "not.a.jwt"):
        response = candidate.access_response(token)
        assert response.status_code == 403
        assert response.json()["detail"] == "Could not validate credentials"


def test_recovery_link_changes_password(candidate):
    token = candidate.recovery_token()
    assert candidate.utils.verify_password_reset_token(token) == candidate.user.email
    response = candidate.reset_response(token)
    assert response.status_code == 200
    assert response.json()["message"] == "Password updated successfully"
    assert candidate.password_matches(candidate.new_password)
    assert not candidate.password_matches(candidate.original_password)


def test_invalid_reset_preserves_password(candidate):
    token = candidate.sign(
        candidate.claims(candidate.user.email, token_type="password_reset"),
        key=candidate.unknown_key,
    )
    assert candidate.utils.verify_password_reset_token(token) is None
    response = candidate.reset_response(token)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    assert candidate.password_matches(candidate.original_password)


def test_access_account_state_statuses(candidate):
    missing = candidate.security.create_access_token(uuid4(), timedelta(minutes=5))
    response = candidate.access_response(missing)
    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    inactive = candidate.security.create_access_token(
        candidate.user.id, timedelta(minutes=5)
    )
    response = candidate.access_response(inactive)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"
