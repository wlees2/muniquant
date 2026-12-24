"""
SEC EDGAR filing monitor for tracked CEFs.

Checks for new N-PORT (monthly portfolio) and N-CSR (semi-annual report) filings.
Extracts a plain-text summary of portfolio composition for downstream Claude analysis.
"""

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime

import httpx

from app.data.cef import CEF_UNIVERSE

logger = logging.getLogger(__name__)

_EDGAR_HEADERS = {"User-Agent": "FiscalFutures research@fiscalfutures.io"}
_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
_FILING_INDEX_URL = "https://www.sec.gov/Archives/edgar/{path}/{accession}-index.htm"
_ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/full-index/"

# Known CIKs — verified against EDGAR full-text search May 2026
CEF_CIKS: dict[str, str] = {
    "PCQ": "0001140411",
    "NAC": "0001074952",
    "PNI": "0001170311",
    "NNY": "0000818850",
    "NXJ": "0001087786",
    "MUC": "0001051004",
    "MYN": "0000882150",
    "NRK": "0001195739",
    "NKX": "0001195738",
    "MUJ": "0001053988",
    "VCV": "0000895531",
    "NCA": "0000818851",
    "NPV": "0000897421",
    "VTN": "0000883265",
    "MPA": "0000891038",
    "NMT": "0000897419",
}

TRACKED_FORMS = {"N-PORT", "N-PORT/A", "NPORT-P", "NPORT-P/A", "N-CSR", "N-CSRS"}


def _get(url: str, timeout: int = 20) -> httpx.Response:
    with httpx.Client(timeout=timeout, headers=_EDGAR_HEADERS) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp


def resolve_cik(ticker: str) -> str | None:
    """Look up CIK from EDGAR company search if not in the hardcoded map."""
    if ticker in CEF_CIKS:
        return CEF_CIKS[ticker]
    name = CEF_UNIVERSE[ticker]["name"]
    try:
        resp = _get(
            f"https://efts.sec.gov/LATEST/search-index?q=%22{name}%22&forms=N-PORT&dateRange=custom&startdt=2020-01-01"
        )
        hits = resp.json().get("hits", {}).get("hits", [])
        if hits:
            cik = str(hits[0]["_source"].get("entity_id", "")).zfill(10)
            logger.info("Resolved CIK for %s: %s", ticker, cik)
            return cik
    except Exception as e:
        logger.warning("CIK lookup failed for %s: %s", ticker, e)
    return None


def get_recent_filings(ticker: str, limit: int = 5) -> list[dict]:
    """
    Return the most recent TRACKED_FORMS filings for a ticker from EDGAR submissions API.
    Each entry: {ticker, cik, form_type, filed_date, period_of_report, accession_number, filing_url}
    """
    cik = CEF_CIKS.get(ticker)
    if not cik:
        logger.warning("No CIK for %s", ticker)
        return []

    padded = cik.lstrip("0").zfill(10)
    try:
        data = _get(_SUBMISSIONS_URL.format(cik=padded)).json()
    except Exception as e:
        logger.error("EDGAR submissions fetch failed for %s: %s", ticker, e)
        return []

    recent = data.get("filings", {}).get("recent", {})
    forms     = recent.get("form", [])
    dates     = recent.get("filingDate", [])
    periods   = recent.get("reportDate", [])
    accessions = recent.get("accessionNumber", [])

    results = []
    for form, filed, period, acc in zip(forms, dates, periods, accessions):
        if form not in TRACKED_FORMS:
            continue
        acc_clean = acc.replace("-", "")
        cik_path  = padded.lstrip("0")
        url = f"https://www.sec.gov/Archives/edgar/full-index/{filed[:4]}/QTR{(int(filed[5:7])-1)//3+1}/"
        filing_url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type={form}&dateb=&owner=include&count=10"
        results.append({
            "ticker": ticker,
            "cik": padded,
            "form_type": form,
            "filed_date": date.fromisoformat(filed) if filed else None,
            "period_of_report": date.fromisoformat(period) if period else None,
            "accession_number": acc,
            "filing_url": f"https://www.sec.gov/Archives/edgar/full-index/{acc_clean[:10]}/{acc_clean}/{acc}-index.htm",
        })
        if len(results) >= limit:
            break

    return results


def _fetch_nport_xml_url(accession: str, cik: str) -> str | None:
    """Find the primary N-PORT XML document URL within a filing."""
    acc_clean = accession.replace("-", "")
    cik_int = str(int(cik))  # strip leading zeros for the data/ path
    index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{accession}-index.htm"
    try:
        html = _get(index_url).text
        # Collect all .xml hrefs, skip XSLT viewer paths (/xslForm...)
        candidates = re.findall(r'href="(/Archives/edgar/[^"]+\.xml)"', html, re.IGNORECASE)
        for path in candidates:
            if "/xslForm" not in path:
                return "https://www.sec.gov" + path
    except Exception as e:
        logger.warning("Filing index fetch failed for %s: %s", accession, e)
    return None


def _parse_nport_xml(xml_text: str) -> dict:
    """
    Extract key summary stats from N-PORT XML:
    - total net assets
    - number of holdings
    - state-level muni exposure (top states by fair value)
    - top 10 holdings by fair value
    """
    ns = {
        "n": "http://www.sec.gov/edgar/nport",
        "": "http://www.sec.gov/edgar/nport",
    }
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        logger.error("N-PORT XML parse error: %s", e)
        return {}

    def find_text(path: str) -> str | None:
        el = root.find(path, ns)
        return el.text.strip() if el is not None and el.text else None

    # N-PORT XML uses <netAssets> (not totNetAssets) and <totAssets>
    total_net_assets = (
        find_text(".//n:netAssets") or find_text(".//{http://www.sec.gov/edgar/nport}netAssets")
    )
    total_assets = (
        find_text(".//n:totAssets") or find_text(".//{http://www.sec.gov/edgar/nport}totAssets")
    )

    holdings = []
    for inv in root.iter("{http://www.sec.gov/edgar/nport}invstOrSec"):
        name_el    = inv.find("{http://www.sec.gov/edgar/nport}name")
        val_el     = inv.find("{http://www.sec.gov/edgar/nport}valUSD")
        state_el   = inv.find(".//{http://www.sec.gov/edgar/nport}stateCondsCode")
        pct_el     = inv.find("{http://www.sec.gov/edgar/nport}pctVal")

        name  = name_el.text.strip()  if name_el  and name_el.text  else "Unknown"
        val   = float(val_el.text)    if val_el   and val_el.text   else 0.0
        state = state_el.text.strip() if state_el and state_el.text else "N/A"
        pct   = float(pct_el.text)    if pct_el   and pct_el.text   else 0.0

        holdings.append({"name": name, "value_usd": val, "state": state, "pct_nav": pct})

    holdings.sort(key=lambda h: h["value_usd"], reverse=True)

    state_exposure: dict[str, float] = {}
    for h in holdings:
        state_exposure[h["state"]] = state_exposure.get(h["state"], 0.0) + h["value_usd"]
    top_states = sorted(state_exposure.items(), key=lambda x: x[1], reverse=True)[:8]

    return {
        "total_net_assets": total_net_assets,
        "total_assets": total_assets,
        "num_holdings": len(holdings),
        "top_holdings": holdings[:10],
        "state_exposure": top_states,
    }


def extract_filing_summary(filing: dict) -> str | None:
    """
    Download the N-PORT XML for a filing and return a plain-text summary
    suitable for passing to Claude.
    """
    xml_url = _fetch_nport_xml_url(filing["accession_number"], filing["cik"])
    if not xml_url:
        logger.warning("No XML URL found for %s %s", filing["ticker"], filing["accession_number"])
        return None

    try:
        xml_text = _get(xml_url, timeout=30).text
    except Exception as e:
        logger.error("N-PORT XML download failed: %s", e)
        return None

    parsed = _parse_nport_xml(xml_text)
    if not parsed:
        return None

    lines = [
        f"Fund: {CEF_UNIVERSE[filing['ticker']]['name']} ({filing['ticker']})",
        f"State focus: {CEF_UNIVERSE[filing['ticker']]['state']}",
        f"Filing type: {filing['form_type']} — period ending {filing['period_of_report']}",
        f"Total net assets: ${parsed.get('total_net_assets', 'N/A')}",
        f"Number of holdings: {parsed.get('num_holdings', 'N/A')}",
        "",
        "State exposure (by fair value USD):",
    ]
    for st, val in parsed.get("state_exposure", []):
        lines.append(f"  {st}: ${val:,.0f}")

    lines += ["", "Top 10 holdings:"]
    for h in parsed.get("top_holdings", []):
        lines.append(f"  {h['name']} ({h['state']}) — ${h['value_usd']:,.0f} ({h['pct_nav']:.2f}% NAV)")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# N-CSR NII per share extraction (for coverage ratio calculation)
# ---------------------------------------------------------------------------

_NCSR_FORMS = {"N-CSR", "N-CSRS"}
# Exhibit keywords — these are NOT the main report document
_EXHIBIT_KEYWORDS = ("cert", "codeeth", "codeofethics", "ex-99", "ex99", "exhibit")


def _fetch_ncsr_html_url(accession: str, cik: str) -> str | None:
    """
    Find the primary N-CSR .htm document URL using the EDGAR JSON filing index,
    which labels each document with its type (N-CSR, N-CSRS, EX-99, etc.).
    Falls back to HTML index scraping if JSON is unavailable.
    """
    acc_clean = accession.replace("-", "")
    cik_int = str(int(cik))
    base = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}"

    # Preferred: JSON index has explicit document type labels
    try:
        data = _get(f"{base}/{accession}-index.json").json()
        items = data.get("directory", {}).get("item", [])
        # Primary document: type is N-CSR or N-CSRS
        for item in items:
            doc_type = item.get("type", "").upper()
            name = item.get("name", "")
            if doc_type in {"N-CSR", "N-CSRS"} and name.lower().endswith(".htm"):
                return f"{base}/{name}"
        # Fallback within JSON: first .htm that isn't an exhibit
        for item in items:
            name = item.get("name", "")
            doc_type = item.get("type", "").upper()
            if name.lower().endswith(".htm") and not doc_type.startswith("EX-"):
                return f"{base}/{name}"
    except Exception:
        pass

    # HTML index fallback (e.g., JSON 404)
    try:
        html = _get(f"{base}/{accession}-index.htm").text
        # Match both direct links and iXBRL viewer-wrapped links (/ix?doc=...)
        direct = re.findall(r'href="(/Archives/edgar/data/[^"]+\.htm)"', html, re.IGNORECASE)
        ixbrl  = re.findall(r'href="/ix\?doc=(/Archives/edgar/data/[^"]+\.htm)"', html, re.IGNORECASE)
        links = ixbrl + direct  # prefer iXBRL-wrapped (primary document comes first)
        if not links:
            return None
        ncsr_links = [l for l in links if "ncsr" in l.lower()]
        if ncsr_links:
            return "https://www.sec.gov" + ncsr_links[0]
        non_exhibit = [
            l for l in links
            if not any(kw in l.lower() for kw in _EXHIBIT_KEYWORDS)
        ]
        if non_exhibit:
            return "https://www.sec.gov" + non_exhibit[0]
        return "https://www.sec.gov" + links[0]
    except Exception as e:
        logger.warning("N-CSR index fetch failed for %s: %s", accession, e)
    return None


def _extract_nii_from_text(text: str, ticker: str) -> float | None:
    """
    Extract semi-annual NII per share for ticker from N-CSR get_text() output.

    Handles two layouts:
    - BlackRock/Invesco/PIMCO: labeled rows ("Net investment income (a) 0.27 ...")
      found in a "Financial Highlights" section near the ticker.
    - Nuveen: one row per period ("{TICKER} {DATE} {NAV} {NII} ...")
      found after "The following data is for a common share outstanding".

    Returns the most recent semi-annual NII per share, or None.
    """
    # Strategy 1: labeled-row format (BlackRock, Invesco, PIMCO)
    # Find a "Financial Highlights" section that contains this ticker,
    # then extract the first value after "Net investment income".
    # For single-fund filings (PIMCO/Invesco), ticker may not appear in the
    # section — fall back to any Financial Highlights section on second pass.
    _NII_PAT = re.compile(
        r"Net investment income\s*(?:\([a-z]\))?\s+\$?\s*(\(?-?[\d,]+\.\d+\)?)(?!\s*%)",
        re.IGNORECASE,
    )
    # Standard-spaced "Financial Highlights" — covers BlackRock/Invesco labeled-row docs.
    # NOTE: intentionally uses a literal space so iXBRL docs with non-breaking spaces
    # (PIMCO) do NOT match here; those are handled by Strategy 3 below.
    fh_sections = [
        text[m.start(): m.start() + 4000]
        for m in re.finditer(r"Financial Highlights", text, re.IGNORECASE)
    ]
    # First pass: require ticker in section (multi-fund docs like BlackRock)
    for section in fh_sections:
        if not re.search(r"\b" + re.escape(ticker) + r"\b", section):
            continue
        nii_m = _NII_PAT.search(section)
        if nii_m:
            try:
                val = float(nii_m.group(1).replace("(", "-").replace(")", "").replace(",", ""))
                if -5.0 < val < 5.0:
                    return val
            except ValueError:
                pass
    # Second pass: no ticker requirement (single-fund Invesco docs)
    for section in fh_sections:
        nii_m = _NII_PAT.search(section)
        if nii_m:
            try:
                val = float(nii_m.group(1).replace("(", "-").replace(")", "").replace(",", ""))
                if -5.0 < val < 5.0:
                    return val
            except ValueError:
                pass

    # Strategy 2: per-row format (Nuveen)
    # Anchor to "The following data is for a common share outstanding",
    # then match: TICKER DATE [footnote] NAV NII
    for m in re.finditer(
        r"The following data is for a common share outstanding", text, re.IGNORECASE
    ):
        section = text[m.end(): m.end() + 6000]
        if not re.search(r"\b" + re.escape(ticker) + r"\b", section):
            continue
        row_m = re.search(
            r"\b" + re.escape(ticker) + r"\s+"
            r"\d{1,2}/\d{1,2}/\d{2,4}\s*"      # date
            r"(?:\([a-z]\))?\s*"                  # optional footnote
            r"\$?\s*([\d,]+\.\d+)\s+"             # NAV start (group 1)
            r"\$?\s*(\(?-?[\d,]+\.\d+\)?)",       # NII per share (group 2)
            section, re.IGNORECASE,
        )
        if row_m:
            try:
                nav = float(row_m.group(1).replace(",", ""))
                nii = float(
                    row_m.group(2).replace("(", "-").replace(")", "").replace(",", "")
                )
                # NAV > 1 confirms we're in the per-share table (not a ratios section)
                if nav > 1.0 and -5.0 < nii < 5.0:
                    return nii
            except ValueError:
                pass

    # Strategy 3: PIMCO consolidated format (last resort)
    # PIMCO iXBRL docs use non-breaking spaces in "Financial Highlights" so the
    # standard-space regex above misses them. Use .{0,3} to catch unicode spacing.
    # Data rows are: "{Fund} MM/DD/YYYY $ {NAV} $ {NII} ..."
    pimco_sections = [
        text[m.start(): m.start() + 5000]
        for m in re.finditer(r"Financial.{0,3}Highlights", text, re.IGNORECASE)
    ]
    for section in pimco_sections:
        m3 = re.search(
            r'\d{1,2}/\d{1,2}/\d{4}.{0,5}\$\s*([\d,]+\.\d+)\s+\$\s*(\(?-?[\d,]+\.\d+\)?)',
            section,
        )
        if m3:
            try:
                nav = float(m3.group(1).replace(",", ""))
                nii = float(m3.group(2).replace("(", "-").replace(")", "").replace(",", ""))
                if nav > 1.0 and -5.0 < nii < 5.0:
                    return nii
            except ValueError:
                pass

    return None


def fetch_ncsr_unii(ticker: str) -> dict | None:
    """
    Fetch the latest N-CSR or N-CSRS for ticker and extract NII per share.
    Returns:
        {"nii_per_share": float, "as_of": date}
    or None if no filing found or parsing fails.
    """
    import time
    from bs4 import BeautifulSoup

    filings = get_recent_filings(ticker, limit=15)
    ncsr_filings = [f for f in filings if f["form_type"] in _NCSR_FORMS]
    if not ncsr_filings:
        logger.warning("No N-CSR filings found for %s", ticker)
        return None

    latest = max(ncsr_filings, key=lambda f: f["filed_date"] or date.min)
    cik = latest["cik"]
    accession = latest["accession_number"]
    period = latest.get("period_of_report")

    html_url = _fetch_ncsr_html_url(accession, cik)
    if not html_url:
        logger.warning("No HTML URL found for %s %s", ticker, accession)
        return None

    time.sleep(0.15)  # EDGAR rate limit
    try:
        html = _get(html_url, timeout=60).text
    except Exception as e:
        logger.error("N-CSR HTML download failed for %s: %s", ticker, e)
        return None

    if len(html) < 50_000:
        logger.warning("N-CSR HTML suspiciously small for %s (%d bytes)", ticker, len(html))
        return None

    try:
        text = BeautifulSoup(html, "lxml").get_text(" ", strip=True)
    except Exception as e:
        logger.warning("BeautifulSoup get_text failed for %s: %s", ticker, e)
        return None

    nii = _extract_nii_from_text(text, ticker)
    if nii is None:
        logger.warning("NII per share parse returned no data for %s", ticker)
        return None

    return {"nii_per_share": nii, "as_of": period, "form_type": latest["form_type"]}


def get_nport_leverage(ticker: str) -> dict | None:
    """
    Fetch the latest N-PORT for ticker and return leverage ratio (total_assets / total_net_assets).
    Returns:
        {"leverage_ratio": float, "as_of": date}
    or None if no filing or parsing fails.
    """
    filings = get_recent_filings(ticker, limit=10)
    nport = next((f for f in filings if f["form_type"] in {"N-PORT", "N-PORT/A", "NPORT-P", "NPORT-P/A"}), None)
    if not nport:
        logger.warning("No N-PORT filing found for %s", ticker)
        return None

    xml_url = _fetch_nport_xml_url(nport["accession_number"], nport["cik"])
    if not xml_url:
        logger.warning("No XML URL found for %s N-PORT %s", ticker, nport["accession_number"])
        return None

    try:
        xml_text = _get(xml_url, timeout=30).text
    except Exception as e:
        logger.error("N-PORT XML download failed for %s: %s", ticker, e)
        return None

    parsed = _parse_nport_xml(xml_text)
    ta = parsed.get("total_assets")
    tna = parsed.get("total_net_assets")
    if not ta or not tna:
        logger.warning("Missing totAssets/totNetAssets in N-PORT for %s", ticker)
        return None

    try:
        ratio = float(ta) / float(tna)
    except (ValueError, ZeroDivisionError) as e:
        logger.warning("Leverage ratio calculation failed for %s: %s", ticker, e)
        return None

    if not (1.0 <= ratio <= 2.5):
        logger.warning("Leverage ratio out of range for %s: %.4f", ticker, ratio)
        return None

    return {"leverage_ratio": round(ratio, 4), "as_of": nport["period_of_report"]}
