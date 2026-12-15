"""Company appendix: NZ employers, their careers pages, live opening counts.

Builds the "Appendix - Companies" sheet at the end of applications.xlsx:

    Company | Sector | Careers page | Feed | Openings | Relevant | Relevant roles | Checked | Notes

Three tiers of accuracy, and the Feed column says which one a row is:

    Greenhouse / Lever / Ashby / SmartRecruiters / Workday / Recruitee / ...
        Public job-board API -> exact live counts ("Openings" is the real total).
    html
        No API, so the careers page HTML is parsed for job links -> approximate
        count, shown with a leading "~" and flagged in Notes.
    manual
        Nothing machine-readable was found -> only the careers link and the
        last date it was looked at.

Usage (from the script directory):
    python3 companies.py --refresh          # probe + fetch, rewrite the sheet
    python3 companies.py --list             # print the sheet contents as a table
    python3 companies.py --refresh --only "Xero,Spark"

A plain --refresh only checks companies that have not been checked in the
last 7 days (max_age, default 7). Pass --max-age 0 to force a full recheck.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
SHEET = "Appendix - Companies"
CACHE_NAME = "company_boards.json"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-NZ,en-GB;q=0.9,en;q=0.8",
}
TIMEOUT = 15

# ---------------------------------------------------------------- relevance

# Titles that count as "relevant for my profile". Mirrors the role keywords
# used elsewhere in the toolkit: data / BI / reporting / insights / analyst.
RELEVANT = re.compile(
    r"\b(analyst|analytics|business intelligence|\bbi\b|insights?|reporting|"
    r"data|intelligence|statistics?|dashboards?|informatics)\b",
    re.I,
)
# Roles that contain a keyword but are not the kind of job Rahul can do.
NOT_RELEVANT = re.compile(
    r"\b(engineer|engineering|developer|architect|scientist\s*\(?\s*phd|"
    r"help ?desk|service desk|desktop|noc\b|support|technician|"
    r"sales|account manager|business development|payroll|"
    r"nurse|midwife|teacher|lecturer|driver|lawyer|solicitor|"
    r"electrician|plumber|carpenter|cleaner|chef|security officer|"
    r"customer service|call cent(?:re|er))\b",
    re.I,
)
# Anything at this level is not a realistic application for 3.5 years.
TOO_SENIOR = re.compile(
    r"\b(chief|head of|general manager|director|vice president|\bvp\b|"
    r"principal|partner|cto|cio|ceo|cfo)\b",
    re.I,
)
# Unpaid / student pipeline noise.
NOISE = re.compile(r"\b(intern|internship|graduate program|scholarship|volunteer)\b", re.I)


def is_relevant(title: str) -> bool:
    t = " ".join(str(title or "").split())
    if not t:
        return False
    if not RELEVANT.search(t):
        return False
    if NOT_RELEVANT.search(t) or TOO_SENIOR.search(t) or NOISE.search(t):
        return False
    return True


# ---------------------------------------------------------------- sources

# (name, sector, careers url)
SEED: list[tuple[str, str, str]] = [
    # ---- banking / finance / insurance
    ("ANZ New Zealand", "Banking", "https://www.anz.co.nz/careers/"),
    ("ASB Bank", "Banking", "https://www.asb.co.nz/careers.html"),
    ("BNZ", "Banking", "https://www.bnz.co.nz/careers"),
    ("Kiwibank", "Banking", "https://www.kiwibank.co.nz/about-us/careers/"),
    ("Westpac New Zealand", "Banking", "https://www.westpac.co.nz/about-us/careers/"),
    ("Reserve Bank of New Zealand", "Banking", "https://www.rbnz.govt.nz/about-us/careers"),
    ("Heartland Bank", "Banking", "https://www.heartland.co.nz/careers"),
    ("TSB", "Banking", "https://www.tsb.co.nz/careers"),
    ("SBS Bank", "Banking", "https://www.sbsbank.co.nz/about-us/careers"),
    ("Co-operative Bank", "Banking", "https://www.co-operativebank.co.nz/about-us/careers"),
    ("Fisher & Paykel Finance", "Finance", "https://www.fisherpaykelfinance.co.nz/careers"),
    ("Fisher Funds", "Finance", "https://www.fisherfunds.co.nz/careers"),
    ("Milford Asset Management", "Finance", "https://milfordasset.com/careers"),
    ("Harbour Asset Management", "Finance", "https://www.harbourasset.co.nz/careers"),
    ("Generate Investment Management", "Finance", "https://www.generate.nz/careers"),
    ("Simplicity", "Finance", "https://simplicity.kiwi/careers"),
    ("Sharesies", "Finance", "https://www.sharesies.nz/careers"),
    ("Kernel Wealth", "Finance", "https://www.kernelwealth.co.nz/careers"),
    ("Craigs Investment Partners", "Finance", "https://www.craigsip.com/careers"),
    ("Forsyth Barr", "Finance", "https://www.forsythbarr.co.nz/about-us/careers/"),
    ("Jarden", "Finance", "https://www.jarden.co.nz/careers"),
    ("NZ Super Fund", "Finance", "https://nzsuperfund.nz/about-us/careers"),
    ("ACC", "Insurance", "https://www.acc.co.nz/about-us/careers/"),
    ("IAG New Zealand", "Insurance", "https://www.iag.co.nz/careers"),
    ("Tower Insurance", "Insurance", "https://www.tower.co.nz/about-us/careers"),
    ("Southern Cross Health Society", "Insurance", "https://www.southerncross.co.nz/about-us/careers"),
    ("nib New Zealand", "Insurance", "https://www.nib.com.au/careers"),
    ("AA Insurance", "Insurance", "https://www.aainsurance.co.nz/careers"),
    ("Vero / Suncorp NZ", "Insurance", "https://www.vero.co.nz/careers"),
    ("Partners Life", "Insurance", "https://www.partnerslife.co.nz/careers"),
    ("Chubb New Zealand", "Insurance", "https://www.chubb.com/nz-en/careers"),
    # ---- telco / tech / digital
    ("Spark New Zealand", "Telco", "https://careers.sparknz.co.nz/"),
    ("One New Zealand", "Telco", "https://one.nz/careers/"),
    ("2degrees", "Telco", "https://www.2degrees.nz/careers"),
    ("Chorus", "Telco", "https://www.chorus.co.nz/careers"),
    ("Vodafone NZ", "Telco", "https://one.nz/careers/"),
    ("Xero", "Tech", "https://www.xero.com/nz/careers/"),
    ("Trade Me", "Tech", "https://careers.trademe.co.nz/"),
    ("Datacom", "Tech", "https://www.datacom.co.nz/careers"),
    ("Vista Group", "Tech", "https://www.vistagroup.co.nz/careers"),
    ("Pushpay", "Tech", "https://pushpay.com/careers"),
    ("Serko", "Tech", "https://serko.com/careers/"),
    ("Gentrack", "Tech", "https://www.gentrack.com/careers/"),
    ("Eroad", "Tech", "https://www.eroad.co.nz/careers/"),
    ("Fusion5", "Tech", "https://www.fusion5.co.nz/careers"),
    ("Theta", "Tech", "https://www.theta.co.nz/careers"),
    ("Intergen", "Tech", "https://www.intergen.co.nz/careers"),
    ("CodeHQ", "Tech", "https://www.codehq.co.nz/careers"),
    ("Halter", "Agri-tech", "https://www.halterhq.com/careers"),
    ("Alimetry", "Health-tech", "https://www.alimetry.com/careers"),
    ("Lumino Health", "Health-tech", "https://www.luminohealth.co.nz/careers"),
    ("Celo Health", "Health-tech", "https://celo.co.nz/careers"),
    ("Tend Health", "Health-tech", "https://tendhealth.co.nz/careers"),
    ("Rocket Lab", "Engineering", "https://www.rocketlab.co.nz/careers"),
    ("Fisher & Paykel Healthcare", "Manufacturing", "https://www.fphcare.com/careers/"),
    ("Gallagher", "Manufacturing", "https://www.gallagher.com/nz/careers"),
    ("Gallagher Fuel Systems", "Manufacturing", "https://www.gallagherfuel.com/careers"),
    # ---- energy / utilities
    ("Genesis Energy", "Energy", "https://www.genesisenergy.co.nz/careers"),
    ("Meridian Energy", "Energy", "https://www.meridianenergy.co.nz/careers"),
    ("Contact Energy", "Energy", "https://contact.co.nz/about-us/careers"),
    ("Mercury NZ", "Energy", "https://www.mercury.co.nz/careers"),
    ("Z Energy", "Energy", "https://z.co.nz/careers/"),
    ("Vector", "Energy", "https://www.vector.co.nz/careers"),
    ("Powerco", "Energy", "https://www.powerco.co.nz/careers/"),
    ("PowerNet", "Energy", "https://www.powernet.co.nz/careers"),
    ("Transpower", "Energy", "https://www.transpower.co.nz/careers"),
    ("Orion New Zealand", "Energy", "https://www.oriongroup.co.nz/careers"),
    ("Wellington Electricity", "Energy", "https://www.welectricity.co.nz/careers"),
    ("Firstlight Network", "Energy", "https://www.firstlightnetwork.co.nz/careers"),
    ("Trustpower", "Energy", "https://www.trustpower.co.nz/careers"),
    ("Watercare", "Utilities", "https://www.watercare.co.nz/about-us/work-with-us"),
    ("Wellington Water", "Utilities", "https://www.wellingtonwater.co.nz/about-us/careers"),
    # ---- retail / FMCG
    ("Woolworths New Zealand", "Retail", "https://www.woolworths.co.nz/careers"),
    ("Foodstuffs North Island", "Retail", "https://www.foodstuffs.co.nz/careers"),
    ("Foodstuffs South Island", "Retail", "https://www.foodstuffs.co.nz/careers"),
    ("The Warehouse Group", "Retail", "https://www.thewarehouse.co.nz/careers"),
    ("Kmart New Zealand", "Retail", "https://www.kmart.co.nz/careers"),
    ("Briscoes Group", "Retail", "https://www.briscoegroup.co.nz/careers"),
    ("Mitre 10", "Retail", "https://www.mitre10.co.nz/careers"),
    ("Bunnings New Zealand", "Retail", "https://www.bunnings.co.nz/careers"),
    ("Farmers", "Retail", "https://www.farmers.co.nz/careers"),
    ("Hallenstein Glasson", "Retail", "https://www.hallensteinglasson.co.nz/careers"),
    ("Fonterra", "FMCG", "https://www.fonterra.com/nz/en/careers.html"),
    ("Sanitarium", "FMCG", "https://www.sanitarium.co.nz/about-us/careers"),
    ("Goodman Fielder NZ", "FMCG", "https://www.goodmanfielder.com/careers/"),
    ("DB Breweries", "FMCG", "https://www.dbb.co.nz/careers"),
    ("Lion", "FMCG", "https://www.lionco.com/careers"),
    ("Asahi Beverages NZ", "FMCG", "https://www.asahi.co.nz/careers"),
    ("Reckitt NZ", "FMCG", "https://careers.reckitt.com/"),
    ("Philip Morris NZ", "FMCG", "https://www.pmi.com/careers"),
    # ---- government
    ("Inland Revenue", "Government", "https://www.ird.govt.nz/about-us/careers"),
    ("Ministry of Social Development", "Government", "https://www.msd.govt.nz/about-msd-and-our-work/work-us/"),
    ("Ministry of Health", "Government", "https://www.health.govt.nz/about-ministry/careers"),
    ("MBIE", "Government", "https://www.mbie.govt.nz/about/work-for-us/"),
    ("Stats NZ", "Government", "https://www.stats.govt.nz/about-us/careers/"),
    ("Ministry of Education", "Government", "https://www.education.govt.nz/about-us/careers"),
    ("Ministry of Justice", "Government", "https://www.justice.govt.nz/about/about-us/careers/"),
    ("Corrections", "Government", "https://www.corrections.govt.nz/about_us/working_with_us"),
    ("Oranga Tamariki", "Government", "https://www.orangatamariki.govt.nz/about-us/careers/"),
    ("Kāinga Ora", "Government", "https://kaingaora.govt.nz/about-us/careers"),
    ("Waka Kotahi NZTA", "Government", "https://www.nzta.govt.nz/about-us/careers"),
    ("Auckland Transport", "Government", "https://at.govt.nz/about-us/work-at-at/"),
    ("Auckland Council", "Local government", "https://www.aucklandcouncil.govt.nz/about-auckland-council/working-for-auckland-council/Pages/default.aspx"),
    ("Wellington City Council", "Local government", "https://wellington.govt.nz/jobs"),
    ("Christchurch City Council", "Local government", "https://www.ccc.govt.nz/council/jobs"),
    ("Hamilton City Council", "Local government", "https://www.hamilton.govt.nz/our-council/careers"),
    ("Tauranga City Council", "Local government", "https://www.tauranga.govt.nz/council/careers"),
    ("Dunedin City Council", "Local government", "https://www.dunedin.govt.nz/council/jobs"),
    ("Greater Wellington", "Local government", "https://www.gw.govt.nz/about-us/work-with-us/"),
    ("Environment Canterbury", "Local government", "https://www.ecan.govt.nz/about-us/careers/"),
    ("Southland District Council", "Local government", "https://www.southlanddc.govt.nz/council/careers/"),
    ("Callaghan Innovation", "Crown entity", "https://www.callaghaninnovation.govt.nz/careers"),
    ("NIWA", "Crown entity", "https://niwa.co.nz/careers"),
    ("ESR", "Crown entity", "https://www.esr.cri.nz/careers/"),
    ("AgResearch", "Crown entity", "https://www.agresearch.co.nz/careers/"),
    ("Plant & Food Research", "Crown entity", "https://www.plantandfood.co.nz/page/careers/"),
    ("Scion", "Crown entity", "https://www.scionresearch.com/careers"),
    ("GNS Science", "Crown entity", "https://www.gns.cri.nz/about-us/careers/"),
    ("NZ Trade & Enterprise", "Crown entity", "https://www.nzte.govt.nz/careers"),
    ("Electoral Commission", "Crown entity", "https://www.elections.nz/about-us/work-for-us/"),
    ("Tertiary Education Commission", "Crown entity", "https://www.tec.govt.nz/about-us/careers"),
    ("NZ Qualifications Authority", "Crown entity", "https://www.nzqa.govt.nz/about-us/careers"),
    ("Education NZ", "Crown entity", "https://www.enz.govt.nz/about-us/careers"),
    ("WorkSafe NZ", "Crown entity", "https://www.worksafe.govt.nz/about-us/careers/"),
    ("Health New Zealand", "Health", "https://www.tewhatuora.govt.nz/careers/"),
    ("Pharmac", "Health", "https://www.pharmac.govt.nz/about/careers/"),
    ("Hauora Māori / Te Aka Whai Ora", "Health", "https://www.teakawhaiora.nz/careers"),
    ("NZ Blood Service", "Health", "https://www.nzblood.co.nz/careers/"),
    # ---- health / education / non-profit
    ("Auckland University of Technology", "Education", "https://www.aut.ac.nz/about/work-at-aut"),
    ("University of Auckland", "Education", "https://www.auckland.ac.nz/en/about-us/work-with-us.html"),
    ("Victoria University of Wellington", "Education", "https://www.wgtn.ac.nz/about/careers"),
    ("University of Otago", "Education", "https://www.otago.ac.nz/human-resources/careers"),
    ("University of Canterbury", "Education", "https://www.canterbury.ac.nz/work-at-uc/"),
    ("Massey University", "Education", "https://www.massey.ac.nz/about/working-at-massey/"),
    ("Waikato University", "Education", "https://www.waikato.ac.nz/about/working-at-waikato/"),
    ("Te Pūkenga", "Education", "https://www.xn--tepkenga-szb.ac.nz/careers"),
    ("Te Omanga Hospice", "Health", "https://www.teomanga.org.nz/careers"),
    ("Plunket", "Non-profit", "https://www.plunket.org.nz/about-plunket/work-with-us/"),
    ("Auckland City Mission", "Non-profit", "https://www.aucklandcitymission.org.nz/careers"),
    ("NZ Red Cross", "Non-profit", "https://www.redcross.org.nz/careers/"),
    ("RNZ", "Media", "https://www.rnz.co.nz/about/careers"),
    ("TVNZ", "Media", "https://www.tvnz.co.nz/careers"),
    ("Stuff", "Media", "https://www.stuff.co.nz/about-us/careers"),
    ("NZME", "Media", "https://www.nzme.co.nz/careers"),
    ("Sky Television", "Media", "https://www.sky.co.nz/careers"),
    # ---- professional services / construction / logistics
    ("Deloitte New Zealand", "Consulting", "https://www.deloitte.com/nz/en/careers.html"),
    ("PwC New Zealand", "Consulting", "https://www.pwc.co.nz/careers.html"),
    ("KPMG New Zealand", "Consulting", "https://kpmg.com/nz/en/home/careers.html"),
    ("EY New Zealand", "Consulting", "https://www.ey.com/en_nz/careers"),
    ("Accenture New Zealand", "Consulting", "https://www.accenture.com/nz-en/careers"),
    ("Grant Thornton NZ", "Consulting", "https://www.grantthornton.co.nz/careers/"),
    ("BDO New Zealand", "Consulting", "https://www.bdo.nz/en-nz/careers"),
    ("Fletcher Building", "Construction", "https://fletcherbuilding.com/careers/"),
    ("Downer New Zealand", "Construction", "https://www.downergroup.com/careers"),
    ("Fulton Hogan", "Construction", "https://www.fultonhogan.com/careers/"),
    ("Higgins", "Construction", "https://www.higgins.co.nz/careers"),
    ("NZ Post", "Logistics", "https://www.nzpost.co.nz/about-us/careers"),
    ("Mainfreight", "Logistics", "https://www.mainfreight.com/careers"),
    ("Freightways", "Logistics", "https://www.freightways.co.nz/careers"),
    ("Toll New Zealand", "Logistics", "https://www.tollgroup.com/careers"),
    ("Air New Zealand", "Aviation", "https://careers.airnewzealand.co.nz/"),
    ("Auckland Airport", "Aviation", "https://www.aucklandairport.co.nz/careers"),
    ("Christchurch Airport", "Aviation", "https://www.christchurchairport.co.nz/careers"),
    ("SkyCity Entertainment", "Hospitality", "https://www.skycityentertainmentgroup.com/careers"),
    ("Summerset", "Retirement", "https://www.summerset.co.nz/about-us/careers/"),
    ("Ryman Healthcare", "Retirement", "https://www.rymanhealthcare.co.nz/careers"),
    ("Metlifecare", "Retirement", "https://www.metlifecare.co.nz/careers"),
    ("Oceania Healthcare", "Retirement", "https://www.oceaniahealthcare.co.nz/careers"),
    ("Bupa New Zealand", "Retirement", "https://www.bupa.co.nz/careers"),
    ("Arvida", "Retirement", "https://www.arvida.co.nz/careers"),
    # ---- recruitment agencies (added 16 Dec 2026)
    ("Hudson", "Recruitment", "https://www.hudson.com/nz/"),
    ("Hays", "Recruitment", "https://www.hays.co.nz/"),
    ("Robert Walters", "Recruitment", "https://www.robertwalters.co.nz/"),
    ("Michael Page", "Recruitment", "https://www.michaelpage.co.nz/"),
    ("Adecco", "Recruitment", "https://www.adecco.co.nz/"),
    ("Randstad", "Recruitment", "https://www.randstad.co.nz/"),
    ("Beyond Recruitment", "Recruitment", "https://www.beyondrecruitment.co.nz/"),
    ("Absolute IT", "Recruitment", "https://www.absoluteit.co.nz/"),
    ("Potentia", "Recruitment", "https://www.potentia.co.nz/"),
    ("Tribe Group", "Recruitment", "https://www.tribe.co.nz/"),
    ("Hunter Campbell", "Recruitment", "https://www.huntercampbell.co.nz/"),
    ("Salt Recruitment", "Recruitment", "https://salt.co.nz/"),
    ("Robert Half", "Recruitment", "https://www.roberthalf.com.au/nz"),
    ("Talent", "Recruitment", "https://www.talent.com/"),
    ("Niche Recruitment", "Recruitment", "https://www.nicherecruitment.co.nz/"),
]

# Careers-page URL patterns that identify a hosted job board, with a regex
# that pulls the tenant/token out of the page source.
DETECTORS: list[tuple[str, str]] = [
    ("workday", r"([A-Za-z0-9\-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_\-]+)"),
    ("greenhouse", r"boards\.greenhouse\.io/([A-Za-z0-9_\-]+)|greenhouse\.io/embed/job_board\?for=([A-Za-z0-9_\-]+)"),
    ("lever", r"jobs\.lever\.co/([A-Za-z0-9\-]+)"),
    ("ashby", r"(?:jobs|api)\.ashbyhq\.com/(?:posting-api/job-board/)?([A-Za-z0-9_\-]+)"),
    ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_\-]+)"),
    ("recruitee", r"([A-Za-z0-9\-]+)\.recruitee\.com"),
    ("teamtailor", r"([A-Za-z0-9\-]+)\.teamtailor\.com"),
    ("bamboohr", r"([A-Za-z0-9\-]+)\.bamboohr\.com"),
    ("pageup", r"([A-Za-z0-9\-]+)\.pageuppeople\.com"),
    ("snaphire", r"([A-Za-z0-9\-]+)\.snaphire\.com"),
    ("talentpropeller", r"([A-Za-z0-9\-]+)\.talentpropeller\.com"),
    ("jobadder", r"([A-Za-z0-9\-]+)\.jobadder\.com"),
    ("jobscore", r"([A-Za-z0-9\-]+)\.jobscore\.com"),
    ("pinpoint", r"([A-Za-z0-9\-]+)\.pinpointhq\.com"),
    ("workable", r"apply\.workable\.com/([A-Za-z0-9_\-]+)"),
]

# Links that look like a company's own job search or vacancy index. Used to
# take one hop from a marketing "Careers" page to the real listing.
JOB_INDEX_LINK = re.compile(
    r"(https?://[^\"'<>\s]*(?:/jobs?\b|/vacanc|/careers?(?:/|$)|jobsearch|search-jobs|"
    r"vacancies|positions|open-roles|join-us|work-with-us|current-opportunities)[^\"'<>\s]*)",
    re.I,
)


def _get(url: str, **kw) -> requests.Response:
    # (connect, read) split so a site that dribbles bytes cannot hold a worker
    # for minutes; a whole refresh would otherwise stall behind six slow pages.
    return requests.get(url, headers=HEADERS, timeout=(6, 12), **kw)


def _post(url: str, payload: dict) -> requests.Response:
    h = dict(HEADERS)
    h["Content-Type"] = "application/json"
    return requests.post(url, headers=h, json=payload, timeout=(6, 12))


# ---------------------------------------------------------------- fetchers
# Each returns (titles, exact: bool). Exact means the count is the true total.


def _titles_greenhouse(token: str):
    r = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs")
    r.raise_for_status()
    return [j.get("title", "") for j in (r.json().get("jobs") or [])], True


def _titles_lever(token: str):
    r = _get(f"https://api.lever.co/v0/postings/{token}?mode=json")
    r.raise_for_status()
    data = r.json()
    return [j.get("text", "") for j in data], True


def _titles_ashby(org: str):
    r = _get(f"https://api.ashbyhq.com/posting-api/job-board/{org}")
    r.raise_for_status()
    return [j.get("title", "") for j in (r.json().get("jobs") or [])], True


def _titles_smartrecruiters(company: str):
    titles, offset = [], 0
    while True:
        r = _get(
            f"https://api.smartrecruiters.com/v1/companies/{company}/postings",
            params={"limit": 100, "offset": offset},
        )
        r.raise_for_status()
        data = r.json()
        batch = data.get("content") or []
        titles += [j.get("name", "") for j in batch]
        offset += len(batch)
        if not batch or offset >= int(data.get("totalFound") or 0):
            break
    return titles, True


def _titles_workday(host: str, tenant: str, site: str):
    titles, offset = [], 0
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    while offset < 500:
        r = _post(url, {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": ""})
        r.raise_for_status()
        data = r.json()
        batch = data.get("jobPostings") or []
        titles += [j.get("title", "") for j in batch]
        offset += len(batch)
        total = int(data.get("total") or 0)
        if not batch or offset >= total:
            break
    return titles, True


def _titles_bamboohr(token: str):
    r = _get(f"https://{token}.bamboohr.com/careers/list")
    r.raise_for_status()
    data = r.json()
    rows = data.get("result") if isinstance(data, dict) else data
    return [j.get("jobOpeningName", "") for j in (rows or [])], True


def _titles_recruitee(token: str):
    r = _get(f"https://{token}.recruitee.com/api/offers/")
    r.raise_for_status()
    return [j.get("title", "") for j in (r.json().get("offers") or [])], True


# Hosted boards with no public JSON: parse the listing HTML and count job links.
# Only links that look like an individual posting (a job path with an id or a
# long slug) are counted, so navigation links do not inflate the number.
_POSTING_HREF = re.compile(
    r'href="([^"]*(?:/jobs?/[\w\-]{2,}|/vacanc(?:y|ies)/[\w\-]{2,}|'
    r'jobId=|/requisition/|/positions?/[\w\-]{2,})[^"]*)"',
    re.I,
)


def _titles_html(page_url: str) -> tuple[list[str], bool]:
    r = _get(page_url)
    r.raise_for_status()
    html = r.text
    host = urlparse(r.url).netloc
    links: dict[str, str] = {}
    for href in _POSTING_HREF.findall(html):
        absu = urljoin(r.url, href).split("?")[0].rstrip("/")
        if urlparse(absu).netloc != host:
            continue
        if absu in links:
            continue
        tail = html.split(href, 1)[1][:400] if href in html else ""
        m = re.search(r">([^<>]{4,90})<", tail)
        links[absu] = " ".join((m.group(1) if m else "").split())
    return [t for t in links.values() if t], False


# ------------------------------------------------------------ SEEK advertiser
# SEEK's public job-search API is the one feed that covers most NZ employers,
# including the many that never expose a usable jobs page. Advertiser ids are
# found once by searching the company name and keeping the advertiser whose
# display name genuinely matches, then cached.

SEEK_API = "https://www.seek.co.nz/api/jobsearch/v5/search"


def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def _seek_query(**params) -> dict:
    p = {"siteKey": "NZ-Main", "where": "All New Zealand", "page": 1,
         "pagesize": 100, "sortmode": "KeywordRelevance"}
    p.update(params)
    r = _get(SEEK_API, params=p)
    r.raise_for_status()
    return r.json()


def _seek_discover(company: str) -> tuple[str, str] | None:
    """Return (advertiser_id, display_name) for a company, or None."""
    target = _norm_name(company)
    try:
        data = _seek_query(keywords=company)
    except Exception:  # noqa: BLE001
        return None
    tally: dict[str, int] = {}
    names: dict[str, str] = {}
    for job in data.get("data") or []:
        adv = (job.get("advertiser") or {}).get("id")
        cn = job.get("companyName") or (job.get("advertiser") or {}).get("description") or ""
        if not adv:
            continue
        names[adv] = cn
        n = _norm_name(cn)
        if not n:
            continue
        if target in n or n in target or difflib.SequenceMatcher(None, target, n).ratio() >= 0.90:
            tally[adv] = tally.get(adv, 0) + 1
    if not tally:
        return None
    adv = max(tally, key=tally.get)
    return adv, names[adv]


def _titles_seek(advertiser_id: str) -> tuple[list[str], bool]:
    titles: list[str] = []
    page, total = 1, None
    while page <= 5:
        data = _seek_query(advertiserId=advertiser_id, page=page)
        total = int(data.get("totalCount") or 0)
        batch = data.get("data") or []
        titles += [j.get("title", "") for j in batch]
        if not batch or len(titles) >= total:
            break
        page += 1
    return titles, True


FETCHERS = {
    "greenhouse": lambda p: _titles_greenhouse(p[0]),
    "lever": lambda p: _titles_lever(p[0]),
    "ashby": lambda p: _titles_ashby(p[0]),
    "smartrecruiters": lambda p: _titles_smartrecruiters(p[0]),
    "workday": lambda p: _titles_workday(*p),
    "recruitee": lambda p: _titles_recruitee(p[0]),
    "bamboohr": lambda p: _titles_bamboohr(p[0]),
    "seek": lambda p: _titles_seek(p[0]),
}



def _detect_in(text: str) -> tuple[str, list[str], str] | None:
    for feed, pattern in DETECTORS:
        m = re.search(pattern, text, re.I)
        if not m:
            continue
        groups = [g for g in m.groups() if g]
        if feed == "workday":
            return "workday", [f"{groups[0]}.{groups[1]}.myworkdayjobs.com", groups[0], groups[2]], m.group(0)
        return feed, groups[:1], m.group(0)
    return None


def detect(company: str, careers_url: str) -> dict:
    """Fetch the careers page (plus one hop to its job index) and locate the feed."""
    try:
        r = _get(careers_url)
        html, final = r.text, r.url
    except Exception as exc:  # noqa: BLE001
        return {"feed": "unreachable", "error": type(exc).__name__, "url": careers_url}

    hit = _detect_in(html + " " + final)
    if hit:
        feed, params, sample = hit
        return {"feed": feed, "params": params, "url": final, "detected": sample[:90]}

    # Marketing careers page: follow the first job-index link and look again.
    candidates = []
    for link in JOB_INDEX_LINK.findall(html):
        absu = urljoin(final, link)
        if urlparse(absu).netloc == urlparse(final).netloc and absu.rstrip("/") == final.rstrip("/"):
            continue
        if absu not in candidates:
            candidates.append(absu)
    for cand in candidates[:3]:
        try:
            r2 = _get(cand)
            hit = _detect_in(r2.text + " " + r2.url)
            if hit:
                feed, params, sample = hit
                return {"feed": feed, "params": params, "url": cand, "detected": sample[:90]}
            if r2.ok and len(r2.text) > 500:
                return {"feed": "html", "params": [r2.url], "url": r2.url}
        except Exception:  # noqa: BLE001
            continue

    # No hosted board: scrape the careers page itself.
    return {"feed": "html", "params": [final or careers_url], "url": final or careers_url}



def refresh_company(company: str, sector: str, careers_url: str, known: dict | None = None) -> dict:
    """Pick the best feed for one company: ATS API, else SEEK advertiser, else HTML.

    Network failures degrade to link-only rows rather than raising, so one dead
    careers page never breaks a refresh.
    """
    rec = {"company": company, "sector": sector, "careers": careers_url}
    known = known or {}

    src = None
    if known.get("feed") in FETCHERS and known.get("params"):
        src = {"feed": known["feed"], "params": known["params"], "url": known.get("url", careers_url)}
    else:
        src = detect(company, careers_url)

    # SEEK covers employers whose own site hides its jobs, so fall back to it
    # whenever the careers page did not yield a real job-board API.
    if src.get("feed") not in FETCHERS:
        seek_id = known.get("seek_id")
        if not seek_id:
            found = _seek_discover(company)
            if found:
                seek_id, seek_name = found
                rec["seek_name"] = seek_name
        if seek_id:
            rec["seek_id"] = seek_id
            src = {"feed": "seek", "params": [seek_id],
                   "url": f"https://nz.seek.com/jobs?advertiserId={seek_id}"}
    rec.update({k: src.get(k) for k in ("feed", "params", "url") if src.get(k) is not None})

    feed, params = rec.get("feed"), rec.get("params")
    if feed in FETCHERS:
        try:
            titles, exact = FETCHERS[feed](params)
            rec.update(titles=titles, exact=exact, error=None)
        except Exception as exc:  # noqa: BLE001
            rec.update(titles=[], exact=False, error=f"{type(exc).__name__}: {exc}"[:120])
    elif feed == "html":
        try:
            titles, exact = _titles_html(params[0])
            rec.update(titles=titles, exact=exact, error=None)
        except Exception as exc:  # noqa: BLE001
            rec.update(titles=[], exact=False, error=f"{type(exc).__name__}: {exc}"[:120])
    else:
        rec.update(titles=[], exact=False, error=rec.get("error"))
    rec["checked"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return rec



# ---------------------------------------------------------------- workbook


def workbook_path(workspace: str | Path) -> Path:
    return Path(workspace) / "applications.xlsx"


def load_cache(workspace: str | Path) -> dict:
    p = Path(workspace) / CACHE_NAME
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_cache(workspace: str | Path, records: dict) -> None:
    p = Path(workspace) / CACHE_NAME
    p.write_text(json.dumps(records, indent=1, ensure_ascii=False), encoding="utf-8")


def _header_style(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="1F4E78")
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


COLUMNS = [
    ("Company", 30),
    ("Sector", 18),
    ("Careers page", 46),
    ("Feed", 16),
    ("Openings", 10),
    ("Relevant", 10),
    ("Relevant roles (up to 5)", 62),
    ("Checked", 13),
    ("Notes", 34),
]


def write_sheet(workspace: str | Path, records: dict) -> Path:
    path = workbook_path(workspace)
    wb = load_workbook(path)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET)          # create_sheet appends -> last tab
    ws.sheet_properties.tabColor = "00838F"

    for i, (name, width) in enumerate(COLUMNS, 1):
        _header_style(ws.cell(1, i, name))
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"

    def sort_key(rec):
        rel = len([t for t in (rec.get("titles") or []) if is_relevant(t)])
        auto = 0 if rec.get("feed") in FETCHERS else 1
        return (auto, -rel, rec.get("company", "").lower())

    row = 1
    for rec in sorted(records.values(), key=sort_key):
        row += 1
        feed = rec.get("feed", "manual")
        titles = rec.get("titles") or []
        rel_titles = [t for t in titles if is_relevant(t)]
        total = len(titles)
        approx = "" if rec.get("exact") else "~"
        # A count is only shown when a board was actually read. A blank cell
        # means "unknown", which is honest; a "0" would claim the employer has
        # no openings.
        readable = bool(rec.get("checked")) and not rec.get("error")
        notes = ""
        if feed == "html" and total < 3:
            # JS-rendered or empty listing page: a scraped count would be a
            # lie, so fall back to a plain link row.
            total, approx, readable = 0, "", False
            feed = "manual"
            notes = "No job-board feed found; check the careers page"
        elif rec.get("error"):
            readable = False
            notes = f"Could not read the live board ({rec['error']})"
        elif feed == "seek":
            adv = rec.get("seek_id") or (rec.get("params") or [None])[0]
            notes = f"SEEK advertiser {adv}: ads this employer posts there"
        elif feed == "html":
            notes = "Approximate: counted from the careers page, not a job-board feed"
        elif feed == "unreachable":
            readable = False
            notes = "Careers page did not respond"
        elif feed not in FETCHERS:
            readable = False
            notes = "No job-board feed found; check the careers page"
        if not rec.get("checked"):
            readable = False
            notes = "Not checked yet"



        ws.cell(row, 1, rec.get("company", ""))
        ws.cell(row, 2, rec.get("sector", ""))
        link = ws.cell(row, 3, rec.get("careers", ""))
        if str(rec.get("careers") or "").startswith("http"):
            link.hyperlink = rec["careers"]
            link.font = Font(color="0563C1", underline="single")
        ws.cell(row, 4, feed)
        ws.cell(row, 5, f"{approx}{total}" if readable else "")
        ws.cell(row, 6, f"{approx}{len(rel_titles)}" if readable else "")
        ws.cell(row, 7, "; ".join(rel_titles[:5]))
        ws.cell(row, 8, rec.get("checked", ""))
        ws.cell(row, 9, notes)

    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(2, row)}"
    wb.save(path)
    return path


def refresh(workspace: str | Path, only: list[str] | None = None, workers: int = 8,
            skip_done: bool = False, max_age: int = 7) -> dict:
    ws_path = Path(workspace)
    cache = load_cache(ws_path)
    seed = {c: (s, u) for c, s, u in SEED}
    seed.update({k: (v.get("sector", ""), v.get("careers", "")) for k, v in cache.items() if k not in seed})

    targets = [(c, *seed[c]) for c in seed if not only or c.lower() in only]
    if skip_done:
        # Resume mode: a company that was reached without an error is done,
        # so an interrupted run (or a dead careers page) costs only one pass.
        targets = [t for t in targets
                   if not (cache.get(t[0], {}).get("checked")
                           and not cache.get(t[0], {}).get("error")
                           or cache.get(t[0], {}).get("feed") == "unreachable")]
    if max_age is not None and not only:
        # Standing instruction (13 Dec 2026): the company check runs at most
        # once a week. Companies already checked within the last max_age
        # days are left alone; use --only for a single company or pass
        # --max-age 0 to force a full recheck.
        cutoff = datetime.now() - timedelta(days=max_age)

        def _stale(c: str) -> bool:
            chk = cache.get(c, {}).get("checked")
            if not chk:
                return True
            try:
                checked = datetime.strptime(str(chk)[:16], "%Y-%m-%d %H:%M")
            except ValueError:
                return True
            return checked < cutoff

        targets = [t for t in targets if _stale(t[0])]
    if not targets:
        path = write_sheet(ws_path, cache)
        print(f"Nothing left to check. Sheet: {path}")
        return cache
    records = dict(cache)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(refresh_company, c, s, u, cache.get(c)): c for c, s, u in targets}
        try:
            for fut in as_completed(futures, timeout=1500):
                c = futures[fut]
                try:
                    records[c] = fut.result(timeout=1)
                except Exception as exc:  # noqa: BLE001
                    records[c] = {"company": c, "sector": seed[c][0], "careers": seed[c][1],
                                  "feed": "manual", "titles": [], "exact": False,
                                  "error": f"{type(exc).__name__}: {exc}"[:120],
                                  "checked": datetime.now().strftime("%Y-%m-%d %H:%M")}
                done += 1
                rec = records[c]
                total = len(targets)
                filled = int(done * 20 / max(total, 1))
                bar = "#" * filled + "-" * (20 - filled)
                print(f"[{done:>3}/{total:>3}] {bar} {int(done * 100 / max(total, 1)):>3}%  "
                      f"{c:<30} {rec.get('feed'):<16} "
                      f"{len(rec.get('titles') or []):>3} openings", flush=True)
                if done % 10 == 0:
                    save_cache(ws_path, records)   # survive a hang or Ctrl+C
        except TimeoutError:
            print(f"\nStopped after {done}/{len(targets)}: the rest timed out. "
                  f"Re-run --refresh to pick them up.", flush=True)
        pool.shutdown(wait=False, cancel_futures=True)


    save_cache(ws_path, records)
    path = write_sheet(ws_path, records)
    auto = [r for r in records.values() if r.get("feed") in FETCHERS and r.get("checked")]
    print(f"\n{len(records)} companies | {len(auto)} with a live feed | sheet: {path}")
    return records


def print_sheet(workspace: str | Path) -> None:
    wb = load_workbook(workbook_path(workspace), read_only=True)
    if SHEET not in wb.sheetnames:
        print("No appendix sheet yet. Run --refresh first.")
        return
    for row in wb[SHEET].iter_rows(values_only=True):
        print(" | ".join("" if v is None else str(v) for v in row))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=str(HERE.parents[3] / "nz-job-hunt"))
    ap.add_argument("--refresh", action="store_true", help="probe every careers page and rewrite the sheet")
    ap.add_argument("--list", action="store_true", help="print the current sheet")
    ap.add_argument("--only", default="", help="comma-separated company names to refresh")
    ap.add_argument("--skip-done", action="store_true", help="only check companies not finished yet")
    ap.add_argument("--max-age", type=int, default=7,
                    help="companies checked within this many days are skipped (default 7)")
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)

    ws = Path(args.workspace)
    if not workbook_path(ws).exists():
        print(f"No tracker at {workbook_path(ws)}")
        return 1
    if args.refresh:
        only = [x.strip() for x in args.only.split(",") if x.strip()]
        refresh(ws, only or None, args.workers, args.skip_done, args.max_age)
    if args.list or not args.refresh:
        print_sheet(ws)
    return 0


if __name__ == "__main__":
    sys.exit(main())
