import sqlite3
import unittest
import test_supreme_evidence as fixture_module
from backend.supreme.extract import extract
from backend.supreme.neon_import import HOST, validate_url, verify_extract

class ImportTests(unittest.TestCase):
    def test_destination_pin(self):
        correct="postgresql://test:fake@"+HOST+"/supreme_research?sslmode=require"
        validate_url(correct)
        for url in (correct.replace("supreme_research","neondb"),
                    correct.replace(HOST,"example.invalid"),
                    correct.replace("require","disable"),
                    correct+"&host=example.invalid"):
            with self.assertRaises(ValueError): validate_url(url)
    def test_verify_extract(self):
        fixture=fixture_module.EvidenceTests()
        fixture.setUp()
        try:
            dest=fixture.path.parent/"extract.db"
            extract(fixture.path,dest)
            with sqlite3.connect(dest) as db:
                self.assertEqual(verify_extract(db)["total_rows"],32)
                db.execute("CREATE TABLE account_details(secret TEXT)")
                with self.assertRaises(ValueError): verify_extract(db)
        finally: fixture.tearDown()
if __name__=="__main__":
    unittest.main()
