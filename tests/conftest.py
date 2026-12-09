"""Shared by every test here.

The brain's store runs on SQLite in every test, whatever DATABASE_URL this machine's environment or .env
carries (docs/supabase-cutover.md): set before any test module imports agents.config. The Postgres tests
(tests/test_store_postgres.py) turn Postgres on for themselves, on the throwaway database that
AGENTS_TEST_DATABASE_URL names or on a local pgserver, never on the live one.
"""
import os

os.environ["AGENTS_SQLITE"] = "1"
