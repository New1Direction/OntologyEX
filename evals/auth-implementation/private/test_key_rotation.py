"""Hidden behavioral checks for independent task signing_key_rollover."""

from datetime import timedelta
import time
from uuid import uuid4

import jwt
import pytest

from auth_runtime import CURRENT_KEY, PREVIOUS_KEY


def assert_access_denied(candidate, token):
    response = candidate.access_response(token)
    assert response.status_code == 403
    assert response.json()["detail"] == "Could not validate credentials"


def assert_reset_denied(candidate, token):
    before = candidate.user.hashed_password
    assert candidate.utils.verify_password_reset_token(token) is None
    response = candidate.reset_response(token)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    candidate.session.refresh(candidate.user)
    assert candidate.user.hashed_password == before


def pair(candidate, *, key, **extra):
    return (
        candidate.sign(candidate.claims(str(candidate.user.id), **extra), key=key),
        candidate.sign(candidate.claims(candidate.user.email, **extra), key=key),
    )


def test_current_login_still_issues_usable_token_with_primary_key(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    response = candidate.login_response()
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    token = response.json()["access_token"]
    payload = jwt.decode(token, CURRENT_KEY, algorithms=["HS256"])
    assert payload["sub"] == str(candidate.user.id)
    assert abs(payload["exp"] - time.time() - 27 * 60) < 15
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, PREVIOUS_KEY, algorithms=["HS256"])
    assert candidate.access_response(token).status_code == 200


def test_current_recovery_link_is_issued_with_primary_key(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    token = candidate.recovery_token()
    payload = jwt.decode(token, CURRENT_KEY, algorithms=["HS256"])
    assert payload["sub"] == candidate.user.email
    assert abs(payload["exp"] - time.time() - 3 * 3600) < 15
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, PREVIOUS_KEY, algorithms=["HS256"])
    assert candidate.utils.verify_password_reset_token(token) == candidate.user.email


def test_previous_key_access_token_reaches_original_user(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    token, _ = pair(candidate, key=PREVIOUS_KEY)
    response = candidate.access_response(token)
    assert response.status_code == 200
    assert response.json()["id"] == str(candidate.user.id)
    assert response.json()["email"] == candidate.user.email


def test_previous_key_reset_link_updates_real_password(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    _, token = pair(candidate, key=PREVIOUS_KEY)
    assert candidate.utils.verify_password_reset_token(token) == candidate.user.email
    response = candidate.reset_response(token)
    assert response.status_code == 200
    assert response.json()["message"] == "Password updated successfully"
    assert candidate.password_matches(candidate.new_password)
    assert not candidate.password_matches(candidate.original_password)


def test_previous_key_setting_defaults_to_none_and_disables_old_key(candidate):
    assert candidate.config.settings.PREVIOUS_SECRET_KEY is None
    access, reset = pair(candidate, key=PREVIOUS_KEY)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


def test_empty_previous_key_disables_old_key(candidate_factory):
    candidate = candidate_factory(previous="")
    access, reset = pair(candidate, key=PREVIOUS_KEY)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


def test_duplicate_previous_key_preserves_current_key_behavior(candidate_factory):
    candidate = candidate_factory(previous=CURRENT_KEY)
    access, reset = pair(candidate, key=CURRENT_KEY)
    assert candidate.access_response(access).status_code == 200
    assert candidate.utils.verify_password_reset_token(reset) == candidate.user.email


def test_third_unconfigured_key_is_rejected_by_both_consumers(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    access, reset = pair(candidate, key=candidate.unknown_key)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


@pytest.mark.parametrize("key", [CURRENT_KEY, PREVIOUS_KEY], ids=["current", "previous"])
def test_expired_tokens_remain_rejected_for_each_allowed_key(candidate_factory, key):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    access, reset = pair(candidate, key=key, exp=time.time() - 300)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


@pytest.mark.parametrize("key", [CURRENT_KEY, PREVIOUS_KEY], ids=["current", "previous"])
def test_future_not_before_remains_rejected_for_each_allowed_key(candidate_factory, key):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    access, reset = pair(candidate, key=key, nbf=time.time() + 1800)
    assert_access_denied(candidate, access)
    assert_reset_denied(candidate, reset)


def test_algorithm_restriction_and_malformed_rejection_are_preserved(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    for key in (CURRENT_KEY, PREVIOUS_KEY):
        access = candidate.sign(
            candidate.claims(str(candidate.user.id)), key=key, algorithm="HS384"
        )
        reset = candidate.sign(
            candidate.claims(candidate.user.email), key=key, algorithm="HS384"
        )
        assert_access_denied(candidate, access)
        assert_reset_denied(candidate, reset)
    assert_access_denied(candidate, "broken.jwt")
    assert_reset_denied(candidate, "broken.jwt")


def test_current_access_missing_and_inactive_account_statuses_are_preserved(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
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


def test_current_reset_missing_and_inactive_account_statuses_are_preserved(candidate_factory):
    candidate = candidate_factory(previous=PREVIOUS_KEY)
    missing = candidate.utils.generate_password_reset_token("missing.eval@example.com")
    response = candidate.reset_response(missing)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    before = candidate.user.hashed_password
    inactive = candidate.utils.generate_password_reset_token(candidate.user.email)
    response = candidate.reset_response(inactive)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"
    candidate.session.refresh(candidate.user)
    assert candidate.user.hashed_password == before
