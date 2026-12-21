"""Optional integration test executed against a disposable PostgreSQL in CI."""

import os
import unittest
import uuid
from unittest.mock import patch

from punar import main


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"), "Requires disposable TEST_DATABASE_URL"
)
class PostgresIntegration(unittest.TestCase):
    def test_persistent_encrypted_case(self):
        old_url, old_pool = main.DATABASE_URL, main.PG_POOL
        main.DATABASE_URL = os.environ["TEST_DATABASE_URL"]
        main.PG_POOL = None
        try:
            main.initialize()
            event = {
                "awb": "TEST-" + str(uuid.uuid4()),
                "ndr_id": "TEST-" + str(uuid.uuid4()),
                "reason_code": "ADDRESS_ISSUE",
                "brand": "CI",
            }
            c = main.start(event, "test-secret")
            self.assertEqual(main.load(c["id"])["key"], "test-secret")
            with main.db() as con:
                stored = con.execute(
                    "SELECT data FROM conversations WHERE id=?", (c["id"],)
                ).fetchone()
                self.assertNotIn(b"test-secret", bytes(stored[0]))
                con.execute("DELETE FROM conversations WHERE id=?", (c["id"],))
        finally:
            if main.PG_POOL:
                main.PG_POOL.close()
            main.DATABASE_URL, main.PG_POOL = old_url, old_pool
