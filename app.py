import datetime as dt
import re
from urllib.parse import urljoin

import mechanicalsoup
from flask import Flask, abort, redirect, request

app = Flask(__name__)
browser = mechanicalsoup.StatefulBrowser()
CCEW_URL = "https://register-of-charities.charitycommission.gov.uk/"
OSCR_URL = "https://www.oscr.org.uk/"
FTC_URL = "https://findthatcharity.uk/"
_ENGLISH_MONTHS = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


_QUALIFIED_LABEL = r"(?:accounts\s+qualified|qualified(?:\s+accounts)?)"
_QUALIFIED_PREFIX = (
    rf"(?:(?:\(\s*{_QUALIFIED_LABEL}\s*\)|\[\s*{_QUALIFIED_LABEL}\s*\])(?:\s*[:;,\-–—]?\s*)"
    rf"|{_QUALIFIED_LABEL}(?:\s*[:;,\-–—]\s*|\s+))"
)


def _matches_fyend(cell_text: str, fyend: dt.datetime) -> bool:
    normalized = " ".join(cell_text.split())
    day = f"0?{fyend.day}" if fyend.day < 10 else str(fyend.day)
    month = _ENGLISH_MONTHS[fyend.month]
    pattern = rf"^(?:{_QUALIFIED_PREFIX})?{day} {month} {fyend.year}(?:\Z|[^\w])"
    return re.match(pattern, normalized, flags=re.IGNORECASE) is not None


def _extract_accounts_href(cells, base_url: str, fyend: dt.datetime) -> str | None:
    if len(cells) > 2:
        for cell in reversed(cells[2:]):
            for link in cell.find_all("a", href=True):
                href = link.get("href")
                if isinstance(href, str):
                    cleaned = href.strip()
                    if cleaned and not _is_note_link(link, cleaned):
                        return urljoin(base_url, cleaned)
        return None

    for link in cells[0].find_all("a", href=True):
        href = link.get("href")
        if isinstance(href, str):
            cleaned = href.strip()
            if cleaned and not _is_note_link(link, cleaned):
                return urljoin(base_url, cleaned)

    for link in cells[1].find_all("a", href=True):
        href = link.get("href")
        if isinstance(href, str):
            cleaned = href.strip()
            if (
                cleaned
                and not _is_note_link(link, cleaned)
                and _matches_fyend(link.get_text(" ", strip=True), fyend)
            ):
                return urljoin(base_url, cleaned)
    return None


def _is_note_link(link, href: str) -> bool:
    path_parts = [part.lower() for part in href.split("?", 1)[0].split("#", 1)[0].split("/") if part]
    if path_parts and path_parts[-1] in {"note", "notes"}:
        return True
    text = " ".join(link.get_text(" ", strip=True).split()).lower()
    return bool(re.fullmatch(r"(?:accounts\s+)?qualified(?:\s+accounts)?|notes?", text))


def get_charity_url(regno: str):
    if regno.startswith("SC"):
        return (
            OSCR_URL
            + "about-charities/search-the-register/charity-details?number={}".format(
                regno
            )
        )
    else:
        return CCEW_URL + "charity-details/?regId={}&subId=0".format(regno)


class StripLinkText(str):
    def __eq__(self, other):
        return self.strip() == other.strip()


@app.route("/")
def homepage():
    return redirect(FTC_URL, code=303)


@app.route("/charity/<regno>")
def charity(regno: str):
    redirect_url = get_charity_url(regno)
    return redirect(redirect_url, code=303)


@app.route("/charity/<regno>/accounts/<fyend>")
def accounts(regno: str, fyend: str):
    user_agent = request.headers.get("User-Agent")
    try:
        fyend = dt.datetime.strptime(fyend, "%Y-%m-%d")
    except ValueError as e:
        abort(400, description=str(e))
    charity_url = get_charity_url(regno)
    if charity_url.startswith(CCEW_URL):
        browser.open(charity_url, headers={"User-Agent": user_agent})
        try:
            browser.follow_link(
                link_text=StripLinkText("Accounts and annual returns"),
                requests_kwargs=dict(
                    headers={"User-Agent": user_agent},
                ),
            )
        except mechanicalsoup.utils.LinkNotFoundError:
            abort(404, description="No accounts available for this charity")
        base_url = browser.url or CCEW_URL
        for tr in browser.get_current_page().find_all("tr", class_="govuk-table__row"):
            cells = tr.find_all("td")
            if len(cells) < 2:
                continue
            row_type = " ".join(cells[0].get_text(" ", strip=True).split()).lower()
            if row_type != "accounts and tar":
                continue
            if not _matches_fyend(cells[1].get_text(" ", strip=True), fyend):
                continue
            href = _extract_accounts_href(cells, base_url, fyend)
            if href:
                return redirect(href, code=303)
        abort(404, description="This account could be found for this charity")
    abort(404, description="Cannot access accounts for this charity")
