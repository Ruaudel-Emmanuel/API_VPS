#!/usr/bin/env python3
"""Tests unitaires pour API_VPS/main.py — fonctions de whitelist et JWT.

Le chargement de whitelist.yaml est mocké pour éviter les dépendances fichier/réseau.
"""
import os
import sys
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(__file__))

# Variables d'environnement de test AVANT l'import de main
os.environ.setdefault("JWT_SECRET", "test-secret-key")
os.environ.setdefault("JWT_ALGORITHM", "HS256")

# Whitelist de test injectée à la place du fichier whitelist.yaml
TEST_WHITELIST = {
    "users": {
        "pi-agent": {
            "scope": ["read:system", "read:db"],
            "allowed_env_keys": ["N8N_DB_PASSWORD"],
            "allowed_file_paths": ["/home/ubuntu/.env"],
            "allowed_db_tables": ["public.workflow_history"],
            "masked_env_keys": ["N8N_DB_PASSWORD"],
            "forbidden_columns": ["password", "api_key", "token", "secret"],
        }
    }
}

import yaml
import fastapi

# Compatibilité : certaines versions récentes de FastAPI n'acceptent plus enum= dans Query()
_orig_query = fastapi.Query
def _safe_query(*a, **kw):
    kw.pop("enum", None)
    return _orig_query(*a, **kw)
fastapi.Query = _safe_query

# main.py ne parse qu'un seul YAML au niveau module (whitelist.yaml) → on le remplace
with patch.object(yaml, "safe_load", return_value=TEST_WHITELIST):
    import main

from main import (
    is_key_allowed, is_path_allowed, is_table_allowed, is_column_allowed,
    mask_value, verify_jwt, JWT_SECRET, JWT_ALGORITHM,
)
from jose import jwt
from fastapi import HTTPException


class TestWhitelist:
    def test_key_allowed_pi_agent(self):
        assert is_key_allowed("pi-agent", "N8N_DB_PASSWORD") is True

    def test_key_not_allowed(self):
        assert is_key_allowed("pi-agent", "AWS_SECRET") is False

    def test_user_unknown(self):
        assert is_key_allowed("hacker", "N8N_DB_PASSWORD") is False

    def test_path_allowed(self):
        assert is_path_allowed("pi-agent", "/home/ubuntu/.env") is True

    def test_path_not_allowed(self):
        assert is_path_allowed("pi-agent", "/etc/shadow") is False

    def test_table_allowed(self):
        assert is_table_allowed("pi-agent", "public", "workflow_history") is True

    def test_table_not_allowed(self):
        assert is_table_allowed("pi-agent", "public", "users") is False

    def test_column_forbidden(self):
        for col in ["password", "token", "secret"]:
            assert is_column_allowed("pi-agent", "public", "workflow_history", col) is False

    def test_column_allowed(self):
        assert is_column_allowed("pi-agent", "public", "workflow_history", "id") is True

    def test_mask_value_masked(self):
        assert mask_value("pi-agent", "N8N_DB_PASSWORD", "secret123") == "***MASKED***"

    def test_mask_value_visible(self):
        assert mask_value("pi-agent", "OTHER_KEY", "visible") == "visible"


class TestJWT:
    def _make_token(self, exp_offset_minutes=15, sub="pi-agent"):
        payload = {
            "sub": sub,
            "exp": datetime.utcnow() + timedelta(minutes=exp_offset_minutes),
            "iat": datetime.utcnow(),
        }
        return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    def test_verify_jwt_valid(self):
        token = self._make_token()
        payload = verify_jwt(token)
        assert payload["sub"] == "pi-agent"

    def test_verify_jwt_expired(self):
        token = self._make_token(exp_offset_minutes=-5)
        with pytest.raises(HTTPException) as exc:
            verify_jwt(token)
        assert exc.value.status_code == 401

    def test_verify_jwt_invalid(self):
        with pytest.raises(HTTPException) as exc:
            verify_jwt("not.a.valid.token")
        assert exc.value.status_code == 401


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
