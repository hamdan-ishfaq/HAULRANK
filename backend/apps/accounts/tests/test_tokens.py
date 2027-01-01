from datetime import timedelta

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.settings import api_settings

from django.contrib.auth import get_user_model
from django.core.cache import cache

User = get_user_model()
TOKEN = "/api/auth/token/"
REFRESH = "/api/auth/token/refresh/"
LOGOUT = "/api/auth/logout/"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()  # login and default throttles share the cache across tests


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def tokens(db, api):
    User.objects.create_user(username="disp", password="test-pass-123")
    res = api.post(TOKEN, {"username": "disp", "password": "test-pass-123"}, format="json")
    assert res.status_code == 200
    return res.data


def test_lifetimes_are_explicit():
    assert api_settings.ACCESS_TOKEN_LIFETIME == timedelta(minutes=5)
    assert api_settings.REFRESH_TOKEN_LIFETIME == timedelta(days=1)


@pytest.mark.django_db
def test_refresh_rotates_and_old_refresh_token_is_blacklisted(api, tokens):
    res = api.post(REFRESH, {"refresh": tokens["refresh"]}, format="json")
    assert res.status_code == 200
    assert "access" in res.data
    assert res.data["refresh"] != tokens["refresh"]

    reused = api.post(REFRESH, {"refresh": tokens["refresh"]}, format="json")
    assert reused.status_code == 401


@pytest.mark.django_db
def test_logout_blacklists_refresh_token(api, tokens):
    res = api.post(LOGOUT, {"refresh": tokens["refresh"]}, format="json")
    assert res.status_code == 204

    after = api.post(REFRESH, {"refresh": tokens["refresh"]}, format="json")
    assert after.status_code == 401


@pytest.mark.django_db
def test_logout_works_with_expired_or_bogus_access_header(api, tokens):
    api.credentials(HTTP_AUTHORIZATION="Bearer not-a-valid-token")
    res = api.post(LOGOUT, {"refresh": tokens["refresh"]}, format="json")
    assert res.status_code == 204


@pytest.mark.django_db
def test_logout_is_idempotent_and_accepts_garbage_refresh(api, tokens):
    assert api.post(LOGOUT, {"refresh": tokens["refresh"]}, format="json").status_code == 204
    assert api.post(LOGOUT, {"refresh": tokens["refresh"]}, format="json").status_code == 204
    assert api.post(LOGOUT, {"refresh": "garbage"}, format="json").status_code == 204


@pytest.mark.django_db
def test_logout_requires_refresh_field(api):
    res = api.post(LOGOUT, {}, format="json")
    assert res.status_code == 400
