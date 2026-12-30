#!/usr/bin/env python3
"""Focused logo normalization tests; all positive-logo URLs are synthetic."""
import unittest
from normalize_firmographics import normalize

COMPANY = "0000031"
LOGO = "https://logos.example.test/stripe-wide.png?size=128&v=1"


def response(logo=None, uuid=COMPANY):
    firm = {"name": "Example", "founded_year": 2010, "headcount_range": "10001+"}
    if logo is not None:
        firm["logo_url"] = logo
    return {"status": "ok", "response": {"data": {
        "uuid": uuid, "firmographic": firm,
        "location": {"hq": {"city": "Example City", "country": "USA"}},
        "industry": {"product_category": "Example Sector"}}}}


class LogoTests(unittest.TestCase):
    def test_concise_retains_actual_field_and_firmographics(self):
        r = normalize(COMPANY, response(LOGO))
        self.assertEqual(r["logo_url"], LOGO)
        self.assertEqual(r["logo_status"], "available")
        self.assertEqual(r["logo_source"], "company_data_concise.firmographic.logo_url")
        self.assertEqual(r["employee_count"], "10001+")
        self.assertEqual(r["founded_year"], 2010)
        self.assertEqual(r["hq_city"], "Example City")

    def test_mcp_text_json(self):
        import json
        r = response(LOGO)
        r["response"] = {"content": [{"type": "text", "text": json.dumps(r["response"])}]}
        self.assertEqual(normalize(COMPANY, r)["logo_url"], LOGO)

    def test_markdown_fallback(self):
        text = f"# Example\n\n*Akta UUID: `{COMPANY}`*\n\n## Firmographic\n- **Logo URL:** [Company logo]({LOGO})\n"
        fallback = {"status": "ok", "response": {"structuredContent": {"result": text}}}
        r = normalize(COMPANY, response(), fallback)
        self.assertEqual(r["logo_url"], LOGO)
        self.assertEqual(r["logo_source"], "company_data.firmographic.logo_url")

    def test_missing_requires_actual_fallback(self):
        with self.assertRaisesRegex(ValueError, "firmographic"):
            normalize(COMPANY, response())

    def test_success_without_logo_is_missing(self):
        r = normalize(COMPANY, response(), response())
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["logo_status"], "missing")
        self.assertEqual(r["logo_url"], "")

    def test_real_error_does_not_discard_profile(self):
        for status in ["error", "restricted"]:
            with self.subTest(status=status):
                r = normalize(COMPANY, response(), {"status": status, "detail": "Actual test failure"})
                self.assertEqual(r["logo_status"], status)
                self.assertEqual(r["founded_year"], 2010)
                self.assertEqual(r["status"], "ok")

    def test_unsafe_logo_is_rejected(self):
        for url in ["javascript:alert(1)", "data:image/svg+xml,<svg/>", "https://a:b@example.test/logo.png", "https://example.test/a\nb", "https://example.test\\@other.test/a"]:
            with self.subTest(url=url):
                r = normalize(COMPANY, response(url), response())
                self.assertEqual(r["logo_url"], "")
                self.assertEqual(r["logo_status"], "invalid")

    def test_other_company_cannot_supply_logo(self):
        with self.assertRaisesRegex(ValueError, "match"):
            normalize(COMPANY, response(LOGO, uuid="00000l1"))

    def test_mcp_error_cannot_be_success(self):
        with self.assertRaisesRegex(ValueError, "isError"):
            normalize(COMPANY, {"status": "ok", "response": {"isError": True}})

    def test_unrelated_section_logo_is_not_a_company_logo(self):
        fallback = {"status": "ok", "response": f"# Example\n*Akta UUID: `{COMPANY}`*\n## Firmographic\n- **Name:** Example\n## Product Offering\n- **Logo URL:** {LOGO}"}
        self.assertEqual(normalize(COMPANY, response(), fallback)["logo_status"], "missing")

    def test_fallback_recovers_available_profile_fields(self):
        text = f"# Example\n*Akta UUID: `{COMPANY}`*\n## Firmographic\n- **Founded Year:** 2010\n- **Headcount Range:** 10001+\n"
        r = normalize(COMPANY, {"status": "error", "detail": "Concise unavailable"}, {"status": "ok", "response": {"result": text}})
        self.assertEqual(r["founded_year"], 2010)
        self.assertEqual(r["employee_count"], "10001+")
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["logo_status"], "missing")


if __name__ == "__main__":
    unittest.main()
