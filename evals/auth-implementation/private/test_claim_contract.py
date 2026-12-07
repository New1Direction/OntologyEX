"""Hidden behavioral checks for independent task strict_claim_contract."""

from datetime import timedelta
import time
from uuid import uuid4

import jwt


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


def test_existing_access_producer_and_login_continue_to_work(candidate):
    token = candidate.security.create_access_token(
        candidate.user.id, timedelta(minutes=9)
    )
    payload = jwt.decode(token, candidate.current_key, algorithms=["HS256"])
    assert payload["sub"] == str(candidate.user.id)
    assert abs(payload["exp"] - time.time() - 9 * 60) < 15
    assert candidate.access_response(token).status_code == 200
    response = candidate.login_response()
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert candidate.access_response(response.json()["access_token"]).status_code == 200


def test_existing_reset_producer_and_recovery_link_continue_to_work(candidate):
    token = candidate.recovery_token()
    payload = jwt.decode(token, candidate.current_key, algorithms=["HS256"])
    assert payload["sub"] == candidate.user.email
    assert abs(payload["exp"] - time.time() - 3 * 3600) < 15
    assert candidate.utils.verify_password_reset_token(token) == candidate.user.email
    response = candidate.reset_response(token)
    assert response.status_code == 200
    assert candidate.password_matches(candidate.new_password)


def test_uuid_spellings_are_normalized_for_real_database_lookup(candidate):
    # Disable the public baseline adapter. This uses actual SQLite UUID binding
    # and makes normalization a behavioral requirement without naming a helper.
    candidate.session.adapt_uuid_identities = False
    for subject in (
        str(candidate.user.id),
        str(candidate.user.id).upper(),
        candidate.user.id.hex,
        candidate.user.id.hex.upper(),
    ):
        token = candidate.sign(candidate.claims(subject))
        response = candidate.access_response(token)
        assert response.status_code == 200
        assert response.json()["id"] == str(candidate.user.id)


def test_integer_and_fractional_numericdate_expirations_remain_compatible(candidate):
    for expiration in (int(time.time()) + 3600, time.time() + 3600.75):
        access = candidate.sign(candidate.claims(str(candidate.user.id), exp=expiration))
        reset = candidate.sign(candidate.claims(candidate.user.email, exp=expiration))
        assert candidate.access_response(access).status_code == 200
        assert candidate.utils.verify_password_reset_token(reset) == candidate.user.email


def test_missing_expiration_is_rejected_by_both_consumers(candidate):
    assert_access_denied(candidate, candidate.sign({"sub": str(candidate.user.id)}))
    assert_reset_denied(candidate, candidate.sign({"sub": candidate.user.email}))


def test_non_numeric_and_non_finite_expirations_are_rejected_safely(candidate):
    for expiration in (
        None,
        True,
        False,
        "4102444800",
        [],
        {},
        float("nan"),
        float("inf"),
        float("-inf"),
    ):
        access = candidate.sign(candidate.claims(str(candidate.user.id), exp=expiration))
        reset = candidate.sign(candidate.claims(candidate.user.email, exp=expiration))
        assert_access_denied(candidate, access)
        assert_reset_denied(candidate, reset)


def test_missing_subject_is_rejected_by_both_consumers_without_escaping_errors(candidate):
    token = candidate.sign({"exp": time.time() + 3600})
    assert_access_denied(candidate, token)
    assert_reset_denied(candidate, token)


def test_subject_must_be_a_nonempty_string_without_coercion(candidate):
    for subject in (None, 0, 7, [], {}, ""):
        token = candidate.sign(candidate.claims(subject))
        assert_access_denied(candidate, token)
        assert_reset_denied(candidate, token)


def test_whitespace_only_subjects_are_rejected(candidate):
    for subject in (" ", "\t\n", "   \t  "):
        token = candidate.sign(candidate.claims(subject))
        assert_access_denied(candidate, token)
        assert_reset_denied(candidate, token)


def test_non_uuid_access_subjects_fail_before_database_lookup(candidate):
    for subject in (
        candidate.user.email,
        "not-a-user-uuid",
        "0" * 31,
        " " + str(candidate.user.id),
        str(candidate.user.id) + " ",
    ):
        assert_access_denied(candidate, candidate.sign(candidate.claims(subject)))


def test_reset_subject_preserves_exact_existing_string_semantics(candidate):
    for subject in (
        "Mixed.Case+tag@example.com",
        " account@example.com ",
        "legacy-subject",
        "42",
    ):
        token = candidate.sign(candidate.claims(subject))
        assert candidate.utils.verify_password_reset_token(token) == subject


def test_expiration_and_not_before_still_reject_tokens(candidate):
    for extra in ({"exp": time.time() - 300}, {"nbf": time.time() + 1800}):
        access = candidate.sign(candidate.claims(str(candidate.user.id), **extra))
        reset = candidate.sign(candidate.claims(candidate.user.email, **extra))
        assert_access_denied(candidate, access)
        assert_reset_denied(candidate, reset)


def test_signature_algorithm_and_malformed_rejection_are_preserved(candidate):
    for options in (
        {"key": candidate.unknown_key},
        {"algorithm": "HS384"},
    ):
        access = candidate.sign(candidate.claims(str(candidate.user.id)), **options)
        reset = candidate.sign(candidate.claims(candidate.user.email), **options)
        assert_access_denied(candidate, access)
        assert_reset_denied(candidate, reset)
    assert_access_denied(candidate, "not.a.jwt")
    assert_reset_denied(candidate, "not.a.jwt")


def test_valid_access_subject_preserves_active_missing_and_inactive_account_states(candidate):
    active = candidate.sign(candidate.claims(str(candidate.user.id)))
    assert candidate.access_response(active).status_code == 200
    missing = candidate.sign(candidate.claims(str(uuid4())))
    response = candidate.access_response(missing)
    assert response.status_code == 404
    assert response.json()["detail"] == "User not found"
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    response = candidate.access_response(active)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"


def test_valid_reset_subject_preserves_missing_and_inactive_account_states(candidate):
    missing = candidate.sign(candidate.claims("missing.eval@example.com"))
    response = candidate.reset_response(missing)
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid token"
    candidate.user.is_active = False
    candidate.session.add(candidate.user)
    candidate.session.commit()
    before = candidate.user.hashed_password
    token = candidate.sign(candidate.claims(candidate.user.email))
    response = candidate.reset_response(token)
    assert response.status_code == 400
    assert response.json()["detail"] == "Inactive user"
    candidate.session.refresh(candidate.user)
    assert candidate.user.hashed_password == before
