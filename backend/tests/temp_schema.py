"""
Tests run against a throwaway SQLite file (one per temporary "schema" name, test_xxxxxxxx) that is
deleted afterwards, so the app's real database is never touched.
"""
from __future__ import annotations

import os
import secrets
from contextlib import contextmanager

from screener.constants import Env
from screener.repositories import Repositories


@contextmanager
def temp_schema():
    name = f"test_{secrets.token_hex(4)}"
    before = os.environ.get(Env.DB_SCHEMA)
    os.environ[Env.DB_SCHEMA] = name          # Settings.load() now points at the temporary schema
    repos = Repositories.for_schema(name)
    try:
        yield repos
    finally:
        repos.db.drop_schema()
        if before is None:
            os.environ.pop(Env.DB_SCHEMA, None)
        else:
            os.environ[Env.DB_SCHEMA] = before
