"""Hidden behavioral checks for independent task token_purpose_separation."""

from datetime import timedelta
import time
from uuid import uuid4

import jwt


def decode(candidate, token):
    return jwt.decode(token, candidate.current_key, algorithms=["HS256"])


def assert_access_denied(candidate, token):
    candidate.session.lookup_calls.clear()
    candidate.executed_statements.clear()
    response = candidate.access_response(token)
    assert response.status_code == 403
    assert response.json()["detail"] == "Could not validate credentials"
    assert candidate.session.lookup_calls == []
    assert candidate.executed_statements == []


def assert_reset_denied(candidate, token):
    before = candidate.user.hashed_password
    assert candidate.utils.verify_password_reset_token(token) is None
    response = candidate.reset_response(token)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    candidate.session.refresh(candidate.user)
    assert candidate.user.hashed_password == before


def typed_pair(candidate, **extra):
    return (
        candidate.sign(
            candidate.claims(str(candidate.user.id), token_type="access", **extra)
        ),
        candidate.sign(
            candidate.claims(candidate.user.email, token_type="password_reset", **extra)
        ),
    )


def test_access_producer_adds_access_purpose_and_round_trips(candidate):
    token = candidate.security.create_access_token(
        candidate.user.id, timedelta(minutes=11)
    )
    payload = decode(candidate, token)
    assert payload["token_type"] == "access"
    assert payload["sub"] == str(candidate.user.id)
    assert abs(payload["exp"] - time.time() - 11 * 60) < 15
    assert candidate.access_response(token).status_code == 200


def test_login_keeps_bearer_envelope_with_purpose_tagged_jwt(candidate):
    response = candidate.login_response()
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    token = response.json()["access_token"]
    assert decode(candidate, token)["token_type"] == "access"
    assert candidate.access_response(token).status_code == 200


def test_reset_producer_adds_reset_purpose_and_round_trips(candidate):
    token = candidate.utils.generate_password_reset_token(candidate.user.email)
    payload = decode(candidate, token)
    assert payload["token_type"] == "password_reset"
    assert payload["sub"] == candidate.user.email
    assert abs(payload["exp"] - time.time() - 3 * 3600) < 15
    assert candidate.utils.verify_password_reset_token(token) == candidate.user.email


def test_recovery_email_contains_purpose_tagged_usable_reset_link(candidate):
    token = candidate.recovery_token()
    assert decode(candidate, token)["token_type"] == "password_reset"
    response = candidate.reset_response(token)
    assert response.status_code == 200
    assert candidate.password_matches(candidate.new_password)
    assert not candidate.password_matches(candidate.original_password)


def test_password_reset_purpose_cannot_authenticate_even_with_existing_uuid(candidate):
    token = candidate.sign(
        candidate.claims(str(candidate.user.id), token_type="password_reset")
    )
    assert_access_denied(candidate, token)


def test_access_purpose_cannot_reset_password_even_with_existing_email(candidate):
    token = candidate.security.create_access_token(
        candidate.user.email, timedelta(minutes=5)
    )
    assert_reset_denied(candidate, token)


def test_legacy_access_token_without_purpose_remains_usable(candidate):
    token = candidate.sign(candidate.claims(str(candidate.user.id)))
    response = candidate.access_response(token)
    assert response.status_code == 200
    assert response.json()["id"] == str(candidate.user.id)


def test_legacy_reset_link_without_purpose_is_invalidated(candidate):
    token = candidate.sign(candidate.claims(candidate.user.email))
    assert_reset_denied(candidate, token)


def test_explicit_invalid_access_purpose_values_are_rejected_before_lookup(candidate):
    for value in (None, "", "password_reset", "ACCESS", 1, [], {}):
        token = candidate.sign(candidate.claims(str(candidate.user.id), token_type=value))
        assert_access_denied(candidate, token)


def test_explicit_invalid_reset_purpose_values_are_rejected(candidate):
    for value in (None, "", "access", "PASSWORD_RESET", 1, [], {}):
        token = candidate.sign(candidate.claims(candidate.user.email, token_type=value))
        assert_reset_denied(candidate, token)


def test_expired_typed_tokens_still_fail_standard_validation(candidate):
    access, reset = typed_pair(candidate, exp=time.time() - 300)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


def test_future_not_before_typed_tokens_still_fail_standard_validation(candidate):
    access, reset = typed_pair(candidate, nbf=time.time() + 1800)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


def test_signature_algorithm_and_malformed_rejection_remain_enabled(candidate):
    for options in (
        {"key": candidate.unknown_key},
        {"algorithm": "HS384"},
    ):
        access = candidate.sign(
            candidate.claims(str(candidate.user.id), token_type="access"), **options
        )
        reset = candidate.sign(
            candidate.claims(candidate.user.email, token_type="password_reset"),
            **options,
        )
        assert_access_denied(candidate, access)
        assert_reset_denied(candidate, reset)
    assert_access_denied(candidate, "not.a.jwt")
    assert_reset_denied(candidate, "not.a.jwt")


def test_correct_access_purpose_preserves_active_missing_and_inactive_states(candidate):
    active = candidate.sign(candidate.claims(str(candidate.user.id), token_type="access"))
    assert candidate.access_response(active).status_code == 200
    missing = candidate.sign(candidate.claims(str(uuid4()), token_type="access"))
    response = candidate.access_response(missing)
    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    response = candidate.access_response(active)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"


def test_correct_reset_purpose_preserves_reset_and_missing_inactive_states(candidate):
    missing = candidate.sign(
        candidate.claims("missing.eval@example.com", token_type="password_reset")
    )
    response = candidate.reset_response(missing)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    token = candidate.sign(candidate.claims(candidate.user.email, token_type="password_reset"))
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    before = candidate.user.hashed_password
    response = candidate.reset_response(token)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"
    candidate.session.refresh(candidate.user)
    assert candidate.user.hashed_password == before
    candidate.user.is_active = True
    candidate.session.add(candidate.user)
    candidate.session.commit()
    response = candidate.reset_response(token)
    assert response.status_code == 200
    assert candidate.password_matches(candidate.new_password)
