import datetime as dt
import unittest
from unittest.mock import PropertyMock, patch

import mechanicalsoup
from bs4 import BeautifulSoup

import app as app_module


def _make_page(rows_html: str) -> BeautifulSoup:
    html = f"<html><body><table><tbody>{rows_html}</tbody></table></body></html>"
    return BeautifulSoup(html, "lxml")


class _NoStrftimeDatetime(dt.datetime):
    def strftime(self, format: str) -> str:
        raise AssertionError("strftime should not be called for locale-independent matching")


class CcewRedirectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app_module.app.test_client()

    def test_homepage_redirects(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], app_module.FTC_URL)

    def test_charity_redirects_ccew_and_oscr(self) -> None:
        resp = self.client.get("/charity/123456")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(
            resp.headers["Location"],
            "https://register-of-charities.charitycommission.gov.uk/charity-details/?regId=123456&subId=0",
        )

        oscr_resp = self.client.get("/charity/SC012345")
        self.assertEqual(oscr_resp.status_code, 303)
        self.assertEqual(
            oscr_resp.headers["Location"],
            "https://www.oscr.org.uk/about-charities/search-the-register/charity-details?number=SC012345",
        )

    def test_accounts_plain_row_redirects(self) -> None:
        page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="https://example.org/accounts-2021.pdf">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open") as mock_open,
            patch.object(app_module.browser, "follow_link") as mock_follow,
            patch.object(app_module.browser, "get_current_page", return_value=page),
        ):
            resp = self.client.get(
                "/charity/123456/accounts/2021-03-31",
                headers={"User-Agent": "unit-test-agent"},
            )

        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], "https://example.org/accounts-2021.pdf")
        mock_open.assert_called_once_with(
            "https://register-of-charities.charitycommission.gov.uk/charity-details/?regId=123456&subId=0",
            headers={"User-Agent": "unit-test-agent"},
        )
        mock_follow.assert_called_once_with(
            link_text=app_module.StripLinkText("Accounts and annual returns"),
            requests_kwargs={"headers": {"User-Agent": "unit-test-agent"}},
        )

    def test_accounts_qualified_rows_redirect(self) -> None:
        cases = [
            (
                "leading indentation beyond 30 chars and nested span",
                f"""
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>{" " * 40}
                        31 March 2021
                        <span class="note">Accounts qualified</span>
                    </td>
                    <td><a href="https://example.org/qualified-1.pdf">Download</a></td>
                </tr>
                """,
                "https://example.org/qualified-1.pdf",
            ),
            (
                "prefix qualified note in parentheses",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>(Qualified)\n<span>31 March 2021</span></td>
                    <td><a href="https://example.org/qualified-2.pdf">Download</a></td>
                </tr>
                """,
                "https://example.org/qualified-2.pdf",
            ),
            (
                "adjacent span without space",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021<span>Qualified</span></td>
                    <td><a href="https://example.org/qualified-3.pdf">Download</a></td>
                </tr>
                """,
                "https://example.org/qualified-3.pdf",
            ),
            (
                "wrapped date with non-breaking spaces",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>Accounts qualified\n31&nbsp;March\n  2021</td>
                    <td><a href="https://example.org/qualified-4.pdf">Download</a></td>
                </tr>
                """,
                "https://example.org/qualified-4.pdf",
            ),
        ]
        for label, row_html, expected_url in cases:
            with self.subTest(label):
                page = _make_page(row_html)
                with (
                    patch.object(app_module.browser, "open"),
                    patch.object(app_module.browser, "follow_link"),
                    patch.object(app_module.browser, "get_current_page", return_value=page),
                ):
                    resp = self.client.get("/charity/123456/accounts/2021-03-31")
                self.assertEqual(resp.status_code, 303)
                self.assertEqual(resp.headers["Location"], expected_url)

    def test_accounts_single_digit_day_matching_and_boundaries(self) -> None:
        padded_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>15 April 2022</td>
                <td><a href="https://example.org/wrong-15.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>25 April 2022</td>
                <td><a href="https://example.org/wrong-25.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>05 April 2022 <span>Accounts qualified</span></td>
                <td><a href="https://example.org/right-05.pdf">Download</a></td>
            </tr>
            """
        )
        unpadded_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>5 April 2022</td>
                <td><a href="https://example.org/right-5.pdf">Download</a></td>
            </tr>
            """
        )
        non_matching_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>15 April 2022</td>
                <td><a href="https://example.org/wrong-15.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>25 April 2022</td>
                <td><a href="https://example.org/wrong-25.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>005 April 2022</td>
                <td><a href="https://example.org/wrong-005.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>5 April 20220</td>
                <td><a href="https://example.org/wrong-year.pdf">Download</a></td>
            </tr>
            """
        )

        for label, page, expected_status, expected_location in [
            ("padded day skips 15 and 25", padded_page, 303, "https://example.org/right-05.pdf"),
            ("unpadded day matches", unpadded_page, 303, "https://example.org/right-5.pdf"),
            ("boundary mismatches return 404", non_matching_page, 404, None),
        ]:
            with self.subTest(label):
                with (
                    patch.object(app_module.browser, "open"),
                    patch.object(app_module.browser, "follow_link"),
                    patch.object(app_module.browser, "get_current_page", return_value=page),
                ):
                    resp = self.client.get("/charity/123456/accounts/2022-04-05")
                self.assertEqual(resp.status_code, expected_status)
                if expected_location is not None:
                    self.assertEqual(resp.headers["Location"], expected_location)

    def test_accounts_first_cell_with_nested_tags(self) -> None:
        page = _make_page(
            """
            <tr class="govuk-table__row">
                <td><span>Accounts</span>\n<span>and TAR</span></td>
                <td>31 March 2021</td>
                <td><a href="https://example.org/nested-cell.pdf">Download</a></td>
            </tr>
            """
        )
        self.assertIsNone(page.find("td").string)
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], "https://example.org/nested-cell.pdf")

    def test_accounts_handles_short_rows_and_missing_links(self) -> None:
        fallback_page = _make_page(
            """
            <tr class="govuk-table__row">
                <th>Type</th>
                <th>Date</th>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td>No link</td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a>Missing href</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="   ">Blank href</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="https://example.org/valid.pdf">Valid</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=fallback_page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], "https://example.org/valid.pdf")

        no_valid_link_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td>No link</td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="">Empty href</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=no_valid_link_page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 404)

    def test_accounts_not_found_and_link_not_found(self) -> None:
        empty_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Annual return</td>
                <td>31 March 2021</td>
                <td><a href="https://example.org/ar.pdf">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=empty_page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 404)

        with (
            patch.object(app_module.browser, "open"),
            patch.object(
                app_module.browser,
                "follow_link",
                side_effect=mechanicalsoup.utils.LinkNotFoundError(),
            ),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 404)

    def test_accounts_invalid_date_and_scottish_charity(self) -> None:
        with patch.object(app_module.browser, "open") as mock_open:
            bad_date_resp = self.client.get("/charity/123456/accounts/not-a-date")
            bad_month_resp = self.client.get("/charity/123456/accounts/2021-13-01")
            sc_resp = self.client.get("/charity/SC012345/accounts/2021-03-31")

        self.assertEqual(bad_date_resp.status_code, 400)
        self.assertEqual(bad_month_resp.status_code, 400)
        self.assertEqual(sc_resp.status_code, 404)
        mock_open.assert_not_called()

    def test_accounts_rejects_dates_in_other_contexts(self) -> None:
        for label, cell_html in [
            ("received date text", "Received 31 March 2021"),
            ("glued alphanumeric characters", "x31 March 2021a"),
        ]:
            with self.subTest(label):
                page = _make_page(
                    f"""
                    <tr class="govuk-table__row">
                        <td>Accounts and TAR</td>
                        <td>{cell_html}</td>
                        <td><a href="https://example.org/wrong.pdf">Download</a></td>
                    </tr>
                    """
                )
                with (
                    patch.object(app_module.browser, "open"),
                    patch.object(app_module.browser, "follow_link"),
                    patch.object(app_module.browser, "get_current_page", return_value=page),
                ):
                    resp = self.client.get("/charity/123456/accounts/2021-03-31")
                self.assertEqual(resp.status_code, 404)

    def test_accounts_skips_prior_year_received_on_target_date(self) -> None:
        page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2020 (received 31 March 2021)</td>
                <td><a href="https://example.org/wrong-2020.pdf">Download</a></td>
            </tr>
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="https://example.org/right-2021.pdf">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], "https://example.org/right-2021.pdf")

    def test_accounts_prefers_download_column_link_over_note_link(self) -> None:
        page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021 <a href="/notes">Qualified accounts</a></td>
                <td><a href="https://example.org/right-download.pdf">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(resp.headers["Location"], "https://example.org/right-download.pdf")

    def test_accounts_ignores_note_only_links_across_column_layouts(self) -> None:
        cases = [
            (
                "date note link with missing download href returns 404",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021 <a href="/notes">Qualified accounts</a></td>
                    <td><a>Missing href</a></td>
                </tr>
                """,
                404,
                None,
            ),
            (
                "date note link with blank download href skips to next valid row",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021 <a href="/notes">Qualified accounts</a></td>
                    <td><a href="   ">Blank</a></td>
                </tr>
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021</td>
                    <td><a href="https://example.org/abc.pdf">Download</a></td>
                </tr>
                """,
                303,
                "https://example.org/abc.pdf",
            ),
            (
                "two-column row with only note link returns 404",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021 <a href="/notes">Qualified accounts</a></td>
                </tr>
                """,
                404,
                None,
            ),
            (
                "four-column row with note link in third col and PDF in fourth col",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021</td>
                    <td><a href="/notes">Qualified</a></td>
                    <td><a href="https://example.org/abc.pdf">Download</a></td>
                </tr>
                """,
                303,
                "https://example.org/abc.pdf",
            ),
        ]
        for label, rows_html, expected_status, expected_url in cases:
            with self.subTest(label):
                page = _make_page(rows_html)
                with (
                    patch.object(app_module.browser, "open"),
                    patch.object(app_module.browser, "follow_link"),
                    patch.object(app_module.browser, "get_current_page", return_value=page),
                ):
                    resp = self.client.get("/charity/123456/accounts/2021-03-31")
                self.assertEqual(resp.status_code, expected_status)
                if expected_url is not None:
                    self.assertEqual(resp.headers["Location"], expected_url)

    def test_accounts_skips_missing_or_blank_anchor_before_valid_link_in_same_cell(self) -> None:
        cases = [
            (
                "missing href before valid link",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021</td>
                    <td>
                        <a>Placeholder</a>
                        <a href="https://example.org/second-valid.pdf">Download</a>
                    </td>
                </tr>
                """,
                "https://example.org/second-valid.pdf",
            ),
            (
                "blank href before valid link",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td>31 March 2021</td>
                    <td>
                        <a href="   ">Blank</a>
                        <a href="https://example.org/second-after-blank.pdf">Download</a>
                    </td>
                </tr>
                """,
                "https://example.org/second-after-blank.pdf",
            ),
            (
                "two-column fallback still works",
                """
                <tr class="govuk-table__row">
                    <td>Accounts and TAR</td>
                    <td><a href="https://example.org/two-col.pdf">31 March 2021</a></td>
                </tr>
                """,
                "https://example.org/two-col.pdf",
            ),
        ]
        for label, row_html, expected_url in cases:
            with self.subTest(label):
                page = _make_page(row_html)
                with (
                    patch.object(app_module.browser, "open"),
                    patch.object(app_module.browser, "follow_link"),
                    patch.object(app_module.browser, "get_current_page", return_value=page),
                ):
                    resp = self.client.get("/charity/123456/accounts/2021-03-31")
                self.assertEqual(resp.status_code, 303)
                self.assertEqual(resp.headers["Location"], expected_url)

    def test_accounts_resolves_relative_and_strips_padded_href(self) -> None:
        relative_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href="/files/abc.pdf">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=relative_page),
        ):
            resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp.status_code, 303)
        self.assertEqual(
            resp.headers["Location"],
            "https://register-of-charities.charitycommission.gov.uk/files/abc.pdf",
        )

        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=relative_page),
            patch.object(
                mechanicalsoup.StatefulBrowser,
                "url",
                new_callable=PropertyMock,
                return_value="https://register-of-charities.charitycommission.gov.uk/charity-search/-/charity-details/123456/accounts-and-annual-returns",
            ),
        ):
            resp_with_browser_url = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(resp_with_browser_url.status_code, 303)
        self.assertEqual(
            resp_with_browser_url.headers["Location"],
            "https://register-of-charities.charitycommission.gov.uk/files/abc.pdf",
        )

        padded_abs_page = _make_page(
            """
            <tr class="govuk-table__row">
                <td>Accounts and TAR</td>
                <td>31 March 2021</td>
                <td><a href=" https://example.org/right.pdf ">Download</a></td>
            </tr>
            """
        )
        with (
            patch.object(app_module.browser, "open"),
            patch.object(app_module.browser, "follow_link"),
            patch.object(app_module.browser, "get_current_page", return_value=padded_abs_page),
        ):
            padded_resp = self.client.get("/charity/123456/accounts/2021-03-31")
        self.assertEqual(padded_resp.status_code, 303)
        self.assertEqual(padded_resp.headers["Location"], "https://example.org/right.pdf")

    def test_matches_fyend_is_locale_independent_and_boundary_safe(self) -> None:
        march_first = _NoStrftimeDatetime(2021, 3, 1)
        self.assertTrue(app_module._matches_fyend("1 March 2021", march_first))
        self.assertTrue(app_module._matches_fyend("01 March 2021", march_first))
        self.assertTrue(
            app_module._matches_fyend("  \n  Accounts qualified\n  1 march 2021 ", march_first)
        )
        self.assertFalse(app_module._matches_fyend("11 March 2021", march_first))
        self.assertFalse(app_module._matches_fyend("21 March 2021", march_first))
        self.assertFalse(app_module._matches_fyend("001 March 2021", march_first))

        march_fifteenth = _NoStrftimeDatetime(2021, 3, 15)
        self.assertTrue(app_module._matches_fyend("15 March 2021", march_fifteenth))
        self.assertFalse(app_module._matches_fyend("015 March 2021", march_fifteenth))

        march_31 = _NoStrftimeDatetime(2021, 3, 31)
        for text in [
            "31 March 2021",
            "31 MARCH 2021",
            "31 March 2021 (Qualified)",
            "31 March 2021\nQualified accounts",
            "(Qualified) 31 March 2021",
            "Qualified: 31 March 2021",
            "Accounts qualified: 31 March 2021",
            "(Accounts qualified) 31 March 2021",
            "31 March 2021(Qualified)",
            "31 March 2021[Qualified]",
            "31 March 2021, Qualified",
            "31 March 2021; Qualified",
            "31 March 2021: Qualified",
            "31 March 2021-Qualified",
            "31 March 2021–Qualified",
            "31 March 2021—Qualified",
        ]:
            with self.subTest(should_match=text):
                self.assertTrue(app_module._matches_fyend(text, march_31))

        for text in [
            "Received 31 March 2021",
            "31 March 2020 (received 31 March 2021)",
            "x31 March 2021a",
            "31 March 2021Note",
            "31 March 20210",
            "131 March 2021",
        ]:
            with self.subTest(should_not_match=text):
                self.assertFalse(app_module._matches_fyend(text, march_31))

        april_5 = _NoStrftimeDatetime(2022, 4, 5)
        self.assertTrue(app_module._matches_fyend("05 April 2022", april_5))
        self.assertTrue(app_module._matches_fyend("5 April 2022", april_5))
        self.assertFalse(app_module._matches_fyend("15 April 2022", april_5))
        self.assertFalse(app_module._matches_fyend("005 April 2022", april_5))


if __name__ == "__main__":
    unittest.main()
