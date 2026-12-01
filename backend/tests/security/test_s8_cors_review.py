"""S8-MR01: CORS configuration security review tests.

Sprint 8 audit gate. These tests formally assert the CORS invariants
required by the security review acceptance criterion:
- Wildcard origins are forbidden in UAT and production.
- Empty origin lists are forbidden in UAT and production.
- Credential flag is correctly reflected in middleware kwargs.
"""

from __future__ import annotations

import pytest

from app.config.cors import get_cors_middleware_kwargs, validate_cors_configuration
from app.config.settings import AppEnv, Settings
from app.core.exceptions import CORSConfigurationError


def test_cors_wildcard_forbidden_in_uat_env() -> None:
    """Wildcard origin must be rejected in UAT — mirrors the production constraint."""
    with pytest.raises(CORSConfigurationError, match="Wildcard origin is forbidden"):
        validate_cors_configuration(
            allowed_origins=["*"],
            allow_credentials=False,
            app_env=AppEnv.UAT,
        )


def test_cors_empty_origins_forbidden_in_prod_env() -> None:
    """An empty allowed_origins list must be rejected in production."""
    with pytest.raises(CORSConfigurationError, match="At least one explicit"):
        validate_cors_configuration(
            allowed_origins=[],
            allow_credentials=False,
            app_env=AppEnv.PROD,
        )


def test_cors_wildcard_with_credentials_always_rejected() -> None:
    """Wildcard origin combined with allow_credentials must always raise."""
    with pytest.raises(CORSConfigurationError, match="Wildcard origin cannot"):
        validate_cors_configuration(
            allowed_origins=["*"],
            allow_credentials=True,
            app_env=AppEnv.LOCAL,
        )


def test_cors_credentials_flag_reflected_in_middleware_kwargs() -> None:
    """allow_credentials must be faithfully passed to the middleware configuration."""
    settings = Settings(
        app_env="local",
        allowed_origins=["http://localhost:3000"],
        allow_credentials=True,
    )
    kwargs = get_cors_middleware_kwargs(settings)
    assert kwargs["allow_credentials"] is True
    assert "http://localhost:3000" in kwargs["allow_origins"]


def test_cors_local_env_permits_explicit_origins_with_credentials() -> None:
    """The local environment must allow explicit loopback origins with credentials."""
    validate_cors_configuration(
        allowed_origins=["http://localhost:3000"],
        allow_credentials=True,
        app_env=AppEnv.LOCAL,
    )
