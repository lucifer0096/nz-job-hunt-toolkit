"""CV + application preparation (Section 3).

- Auto-tailor CV per role: reorder + reword existing CV content only; no
  fabricated experience; honest gap list; output Markdown + DOCX + PDF
  (PDF rendered via headless Chromium print-to-PDF; no PDF library needed
  here if Playwright + Chromium + pwlibs are present; honest failure
  otherwise)
- Select among master CVs (recommended_cv + list + match score per variant)
- Reorder skills + bullets to surface matched keywords first
- Honest gap + "don't claim X" list
- Cover letter generator (role-specific; uses matched evidence; honest
  can't-claim list; tone + length; saved versions)
- ATS keyword optimiser (keyword coverage per section; required vs nice;
  missing required keywords; honest caveat)
- CV versioning per job + which variant performs best per source/role
- Interview prep (likely questions; STAR scaffolds drawn from real evidence
  with honest placeholders; competency checklist; company research summary;
  honest gaps; follow-up + recruiter outreach)
- Recruiter outreach + follow-up (LinkedIn + email drafts; schedule)
- Profile auto-update (suggestions; explicit approval required to apply)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv_export  # noqa: E402  (ATS-safe DOCX + selectable-text PDF, issue #6)

OUTPUT_DIR_NAME = "CV and Cover letter"


def _output_dir(workspace: str | Path) -> Path:
    """Choose generated-output folder.

    Priority:
    1. ``NZ_JOB_HUNT_OUTPUT_DIR`` explicit output folder;
    2. ``E:\\CV and Cover letter`` / ``/mnt/e/CV and Cover letter`` when
       E drive is mounted;
    3. ``<workspace>/CV and Cover letter`` local repo fallback.

    Nothing existing is removed. Generated outputs are added in place.
    """
    explicit_output = os.environ.get("NZ_JOB_HUNT_OUTPUT_DIR", "").strip()
    if explicit_output:
        out_dir = Path(explicit_output)
    elif Path("/mnt/e").is_dir():
        out_dir = Path("/mnt/e") / OUTPUT_DIR_NAME
    else:
        out_dir = Path(workspace) / OUTPUT_DIR_NAME
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def _safe_filename_component(value: str, limit: int, fallback: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", (value or ""))[:limit].strip("-")
    return safe or fallback


_LINK_RE = re.compile(
    r"(https?://[^\s|]+|www\.[^\s|]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|linkedin\.com/[^\s|]+|github\.com/[^\s|]+)",
    re.I,
)


def _hyperlink_target(display: str) -> str:
    """Map display text to a correct external target (never swapped)."""
    d = (display or "").strip().rstrip(".,;")
    if re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", d):
        return "mailto:" + d
    if d.lower().startswith(("http://", "https://")):
        return d
    return "https://" + d


def _append_runs_with_hyperlinks(p_element, text: str, doc, base_rPr=None, bold: bool = False) -> None:
    """Append runs to ``p_element``, wrapping URLs/emails in real hyperlinks.

    Display text is preserved exactly. The hyperlink run carries
    ``w:rStyle Hyperlink`` plus the template run properties, matching the
    user's hand-made hyperlinks. Plain segments keep the template rPr.
    """
    from copy import deepcopy

    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    text = text or ""
    segments: list[tuple[str, str | None]] = []
    pos = 0
    for match in _LINK_RE.finditer(text):
        if match.start() > pos:
            segments.append((text[pos:match.start()], None))
        display = match.group(0)
        segments.append((display, _hyperlink_target(display)))
        pos = match.end()
    if pos < len(text) or not segments:
        segments.append((text[pos:], None))

    for segment, target in segments:
        if not segment:
            continue
        run = OxmlElement("w:r")
        rPr = deepcopy(base_rPr) if base_rPr is not None else OxmlElement("w:rPr")
        if target:
            for old_style in rPr.findall(qn("w:rStyle")):
                rPr.remove(old_style)
            r_style = OxmlElement("w:rStyle")
            r_style.set(qn("w:val"), "Hyperlink")
            rPr.insert(0, r_style)
        if bold and rPr.find(qn("w:b")) is None:
            # rStyle must stay first in rPr child order.
            rPr.insert(1 if target else 0, OxmlElement("w:b"))
        run.append(rPr)
        text_node = OxmlElement("w:t")
        text_node.text = segment
        text_node.set(qn("xml:space"), "preserve")
        run.append(text_node)
        if target:
            hyperlink = OxmlElement("w:hyperlink")
            r_id = doc.part.rels.get_or_add_ext_rel(RT.HYPERLINK, target)
            hyperlink.set(qn("r:id"), r_id)
            hyperlink.set(qn("w:history"), "1")
            hyperlink.append(run)
            p_element.append(hyperlink)
        else:
            p_element.append(run)


# ---------- helpers ----------

def _norm(x) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()


def _norm_key_skill(x) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(x or "").lower()).strip()


def _term_in(needle, haystack) -> bool:
    try:
        from common import term_in  # type: ignore
        return term_in(needle, haystack or "")
    except Exception:
        return _norm_key_skill(needle) in _norm_key_skill(haystack)


def _master_cv_dirs(workspace: str | Path | None = None) -> list[Path]:
    ws = Path(workspace) if workspace else Path(".")
    repo_project = Path(__file__).resolve().parents[3] / "NZ-Jobs-Dashboard"  # repo root... adjust
    candidates = [
        ws / "Master CVs",
        ws.parent / "Master CVs",
        Path("Master CVs"),
        Path("NZ-Jobs-Dashboard/Master CVs"),
        repo_project / "Master CVs",
    ]
    configured_master_cvs = os.environ.get("NZ_MASTER_CVS", "").strip()
    if configured_master_cvs:
        candidates.insert(0, Path(configured_master_cvs))
    if Path("/mnt/e").is_dir():
        candidates.extend([
            Path("/mnt/e/NZ-Jobs-Dashboard/Master CVs"),
            Path("/mnt/e/NZ-Jobs-Dashboard/nz-job-hunt/Master CVs"),
            Path("/mnt/e/Master CVs"),
        ])
    out = []
    for c in candidates:
        if c.is_dir():
            out.append(c)
    return out


def find_master_cvs(workspace: str | Path | None = None) -> list[Path]:
    """Return master CV files (.docx/.md/.txt/.html/.pdf); no invented CVs."""
    files: list[Path] = []
    seen = set()
    for d in _master_cv_dirs(workspace):
        try:
            for p in sorted(d.iterdir()):
                if p.is_file() and not p.name.startswith("~$"):
                    if p.suffix.lower() in {".docx", ".md", ".txt", ".markdown", ".html", ".htm", ".pdf"}:
                        lowered_name = p.name.lower()
                        if lowered_name.startswith("readme"):
                            continue
                        if any(marker in lowered_name for marker in ["cover-letter", "cover letter", "cover_letter"]):
                            continue   # reference letters are not master CVs
                        if p.name not in seen:
                            seen.add(p.name); files.append(p)
        except Exception:
            pass
    return files


def read_cv_text(path: Path) -> str:
    """Read master CV contents to plain text (DOCX + markdown + text + HTML; PDF if pypdf)."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".docx":
            from docx import Document
            doc = Document(str(path))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            parts.append(cell.text.strip())
            return "\n".join(parts)
        if suffix in {".md", ".txt", ".markdown"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        if suffix in {".html", ".htm"}:
            raw = path.read_text(encoding="utf-8", errors="ignore")
            return re.sub(r"<[^>]+>", " ", raw)
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader  # type: ignore
                return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
            except Exception:
                return ""
    except Exception:
        return ""
    return ""


# ---------- variant selection + per-variant scoring ----------

def recommended_cv(title: str, match_skills: list[str] | str = "") -> str:
    try:
        from matching import title_family  # type: ignore
    except Exception:
        title_family = None
    t = (title or "").lower()
    skills = (match_skills if isinstance(match_skills, str) else " ".join(match_skills)).lower()
    blob = t + " " + skills

    def _name(suffix):
        for p in find_master_cvs():
            if suffix.lower() in p.name.lower():
                return p.name
        return suffix + ".docx"

    if any(k in blob for k in ["data analyst", "analytics", "bi", "reporting", "insights", "statistics", "sql", "tableau", "power bi"]):
        return _name("Data-Analyst")
    if any(k in blob for k in ["implementation", "consultant", "project", "solution", "deployment", "onboarding"]):
        return _name("Implementation-Consultant")
    if any(k in blob for k in ["application", "support", "systems", "technical", "sap", "dynamics", "netsuite", "workday", "servicenow"]):
        return _name("Application-Specialist")
    return _name("Business-Analyst")


def _demanded_skills(profile: dict, jd_text: str) -> list[str]:
    try:
        from common import jd_skill_terms, profile_skills  # type: ignore
        return jd_skill_terms(profile or {"skills": []}, jd_text or "")
    except Exception:
        skills = (profile or {}).get("skills", []) or []
        return [s for s in skills if _term_in(s, jd_text)]


def _cv_text_for_variant(variant_name: str, workspace=None) -> str:
    for p in find_master_cvs(workspace):
        if variant_name.lower() in p.name.lower():
            return read_cv_text(p)
    return ""


def score_variants(profile: dict, jd_text: str, match_skills: list[str] | None = None, workspace=None) -> list[dict]:
    """Match score per master CV variant (keyword overlap against JD; honest
    'no evidence' when CV absent); picks which CV covers most demanded
    skills. No invented claims."""
    demanded = match_skills or _demanded_skills(profile, jd_text)
    variants = find_master_cvs(workspace)
    out = []
    for v in variants:
        text = read_cv_text(v)
        matched = [s for s in demanded if _term_in(s, text)]
        missing = [s for s in demanded if s not in matched]
        score = (len(matched) / len(demanded) * 100) if demanded else None
        out.append({
            "variant": v.name,
            "matched_skills": matched,
            "missing_skills": missing,
            "match_percent": round(score, 1) if score is not None else None,
            "evidence_lines": _evidence_lines(text, matched, 5),
        })
    out.sort(key=lambda x: (x["match_percent"] or -1), reverse=True)
    return out


def _evidence_lines(text, skills, n=5):
    lines = []
    for s in skills:
        for line in (text or "").split("\n"):
            if _term_in(s, line):
                lines.append({"skill": s, "snippet": line.strip()[:180]}); break
        if len(lines) >= n: break
    return lines


# ---------- CV section extraction + reordering ----------

CV_SECTION_HEADERS = {
    "summary": re.compile(r"^(professional summary|summary|profile|professional profile|about me|personal statement)\s*$", re.I),
    "skills": re.compile(r"^(skills|technical skills|key skills|competencies|core competencies|core skills(?: and tools)?|skills & tools|skills and tools)\s*$", re.I),
    "experience": re.compile(r"^(experience|work experience|employment history|professional experience|career history)\s*$", re.I),
    "projects": re.compile(r"^(projects|personal projects|key projects|portfolio|selected portfolio projects.*)\s*$", re.I),
    "education": re.compile(r"^(education|academic background|qualifications)\s*$", re.I),
}


def extract_cv_sections(text) -> dict:
    """Split CV plain text into sections by common headings; honest partial."""
    sections = {k: [] for k in CV_SECTION_HEADERS} | {"other": []}
    current = "other"
    for line in (text or "").split("\n"):
        s = line.strip()
        if not s:
            sections[current].append(""); continue
        matched_section = None
        for name, pat in CV_SECTION_HEADERS.items():
            if pat.match(s.rstrip(":")):
                matched_section = name; break
        if matched_section:
            if matched_section == "projects":
                match = re.match(r"^selected portfolio projects\s*-\s*(.+)$", s, re.I)
                if match:
                    sections["projects"].append("Portfolio: " + match.group(1).strip())
            current = matched_section; continue
        sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _reorder_bullets_by_keywords(text, keywords) -> str:
    """Reorder contiguous bullet blocks only; preserve content + project boundaries."""
    if not text:
        return text
    keywords_n = [k for k in keywords if k]

    def is_bullet(line):
        stripped = line.strip()
        return stripped.startswith(("-", "*", "•", "–")) or bool(re.match(r"^\d+\.", stripped))

    def hits(line):
        return sum(1 for keyword in keywords_n if _term_in(keyword, line))

    lines = text.split("\n")
    out = []
    i = 0
    while i < len(lines):
        if not is_bullet(lines[i]):
            out.append(lines[i])
            i += 1
            continue
        block = []
        while i < len(lines) and is_bullet(lines[i]):
            block.append(lines[i])
            i += 1
        # Python's sort is stable; no lines are added, removed, or reworded.
        out.extend(sorted(block, key=hits, reverse=True))
    return "\n".join(out)


def _reorder_skills(text, match_skills) -> str:
    """Return original skills content unchanged.

    Matched keywords are surfaced separately. In particular, never split on
    commas inside parentheses or reorder pieces of an original skills line.
    """
    return text or ""


def tailor_cv_markdown(
    master_cv_path: Path,
    role_title: str,
    jd_text: str,
    company: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
) -> dict:
    """Generate clean tailored CV in Markdown.

    Reorder + reword-light existing content only; no fabricated experience.
    Original content is retained; match/gap/honest checks are returned
    separately, not injected into CV body."""
    cv_text = read_cv_text(Path(master_cv_path))
    match_skills = match_skills or []
    missing_skills = missing_skills or []
    sections = extract_cv_sections(cv_text)

    # Personal header preserved (first non-empty 'other' lines like name/contact)
    header_lines = []
    for line in (cv_text or "").split("\n")[:12]:
        if line.strip():
            header_lines.append(line.strip())
        if len(header_lines) >= 4: break
    name_line = header_lines[0] if header_lines else "CV"

    summary_original = sections.get("summary", "").strip()
    summary_md = summary_original or "(Original professional summary not detected in source CV; add your real summary.)"

    skills_md = _reorder_skills(sections.get("skills", ""), match_skills)

    experience_md = _reorder_bullets_by_keywords(sections.get("experience", ""), match_skills)
    projects_md = _reorder_bullets_by_keywords(sections.get("projects", ""), match_skills)

    gap_list = missing_skills or []
    cannot_claim = list(gap_list)

    other_lines = [line.strip() for line in sections.get("other", "").split("\n") if line.strip()]
    if other_lines and other_lines[0].lower() == name_line.lower():
        other_lines = other_lines[1:]
    contact_md = "\n".join(other_lines)
    md = f"""# {name_line}

{contact_md}

## Professional Summary

{summary_md}

## Skills

{skills_md or "(No skills section detected in source CV; list your real skills.)"}

## Experience

{experience_md or sections.get("experience", "") or "(No experience section detected in source CV.)"}

## Projects

{projects_md or sections.get("projects", "") or "(No projects section detected in source CV; omit if not applicable.)"}

## Education

{sections.get("education", "") or "(No education section detected in source CV.)"}"""

    return {
        "markdown": md,
        "sections": sections,
        "match_skills": match_skills,
        "missing_skills": missing_skills,
        "honest_gaps": cannot_claim,
        "master_cv": Path(master_cv_path).name,
        "role_title": role_title,
        "company": company,
    }



NBA_ANALYTICS_PROJECT = [
    "NBA Analytics | Python, Streamlit, Data Analytics, GitHub Actions",
    "Built NBA + WNBA analytics dashboard + data pipeline tracking schedules, scores, standings, player profiles, awards + all-time + GOAT boards + per-season trends + rankings across collected seasons.",
    "Used ESPN data + transparent formulas + leak-free LightGBM projections + PuLP lineup optimisation + offline-first dashboard fallbacks + daily GitHub Actions refreshes.",
]

ONLINE_RETAIL_CLV_PROJECT = [
    "Online Retail Sales & Customer Lifetime Value Analysis | Excel, PivotTables, CLV",
    "Cleaned + analysed ~500k invoice lines across 4,372 customers; measured revenue + order value + repeat customers + product + time + geography + CLV + customer segmentation + retention + marketing priorities.",
    "Validated ~ 500k transactions; top 20% customers generate ~ 75% revenue; identified high-value + priority segments + practical commercial recommendations through interactive dashboard + insights.",
]


def recommended_project_changes(role_title: str = "", company: str = "", jd_text: str = "") -> dict:
    """Verified role-specific project curation for supported roles; no invented claims."""
    company_key = _norm(company).lower()
    role_key = _norm(role_title).lower()
    basketball_nz = any(marker in company_key for marker in ["basketball new zealand", "basketball nz", "basketball aotearoa"])
    insights_role = any(marker in role_key for marker in ["data insights analyst", "data & insights analyst", "data analyst", "business intelligence analyst", "reporting analyst"])
    if basketball_nz and insights_role:
        return {
            "extra_projects": [NBA_ANALYTICS_PROJECT, ONLINE_RETAIL_CLV_PROJECT],
            "remove_projects": ["NZ Jobs Dashboard"],
            "replacements": {"Auckland": "Wellington"} if "wellington" in (jd_text or "").lower() else {},
        }
    return {"extra_projects": [], "remove_projects": [], "replacements": {}}


def render_docx_preserving_master_format(
    master_cv_path: Path,
    out_path: Path,
    role_title: str = "",
    company: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    insert_match_keywords: bool = False,
    insert_repositioning: bool = False,
    append_honest_checks: bool = False,
    center_header: bool = True,
    replacements: dict[str, str] | None = None,
    extra_projects: list[list[str]] | None = None,
    remove_projects: list[str] | None = None,
) -> Path:
    """Render a tailored DOCX without rebuilding master formatting.

    Start with an exact copy of a master ``.docx`` package. Keep original
    paragraphs + runs + order, styles, numbering, fonts, theme, page setup,
    headers + footers. Insert cloned-formatting paragraphs only.

    Original content + ordering are retained by default. Explicit verified
    ``remove_projects`` can remove named original projects when rendering a
    tailored copy; original master itself remains unchanged. Additional
    re-positioning, match-keyword + honest-check content is opt-in.
    ``extra_projects`` inserts verified projects before Education.
    ``replacements`` supports exact run-level text replacement (for example,
    changing contact location from Auckland to Wellington). Original master
    itself remains unchanged; output removals require explicit verified
    ``remove_projects``.
    """
    from copy import deepcopy

    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    source = Path(master_cv_path)
    out_path = Path(out_path)
    if source.suffix.lower() != ".docx":
        raise ValueError("Master-format-preserving renderer requires a .docx master CV")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, out_path)
    doc = Document(str(out_path))

    match_skills = match_skills or []
    missing_skills = list(dict.fromkeys(missing_skills or []))
    title_company = (role_title or "targeted role") + (f" at {company}" if company else "")

    def remove_named_project(project_name: str) -> bool:
        """Remove a title + its two following lines only in rendered output."""
        for para in list(doc.paragraphs):
            if not para.text.strip().lower().startswith(project_name.lower()):
                continue
            title_xml = para._p; parent = title_xml.getparent(); sibling = title_xml.getnext(); parent.remove(title_xml); removed_lines = 0
            while sibling is not None and removed_lines < 2:
                following_sibling = sibling.getnext()
                if sibling.tag == qn("w:p"):
                    sibling_text = "".join(sibling.itertext()).strip()
                    if sibling_text.upper() in {"EDUCATION", "ACADEMIC BACKGROUND", "QUALIFICATIONS"}:
                        break
                    parent.remove(sibling); removed_lines += 1
                sibling = following_sibling
            return True
        return False

    for project_name in (remove_projects or []):
        remove_named_project(project_name)

    def para_key(text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip().lower().rstrip(":")

    def find_para(names: list[str], startswith=False):
        for index, para in enumerate(doc.paragraphs):
            key = para_key(para.text)
            if (key in names if not startswith else any(key.startswith(name) for name in names)):
                return index, para
        return None, None

    def cloned_paragraph(template_para, text: str, run_template=None, bold=False, keep_numbering=False):
        p = deepcopy(template_para._p)
        pPr = p.pPr
        if pPr is not None and not keep_numbering:
            numPr = pPr.find(qn("w:numPr"))
            if numPr is not None:
                pPr.remove(numPr)
        for child in list(p):
            if child.tag == qn("w:pPr"):
                continue
            p.remove(child)

        run_template = run_template or template_para
        source_runs = list(run_template.runs)
        # Runs inside hyperlinks are not in .runs; fall back to any w:r so a
        # hyperlink template still contributes its run properties.
        base_rPr = None
        if source_runs:
            base_rPr = source_runs[0]._r.rPr
        if base_rPr is None:
            any_run = run_template._p.find(qn("w:r"))
            if any_run is not None:
                base_rPr = any_run.find(qn("w:rPr"))
        _append_runs_with_hyperlinks(p, text, doc, base_rPr=base_rPr, bold=bold)
        return p

    def insert_before(anchor, text: str, template_para, run_template=None, keep_numbering=False):
        anchor._p.addprevious(cloned_paragraph(template_para, text, run_template, keep_numbering=keep_numbering))

    def insert_after(anchor, text: str, template_para, run_template=None, keep_numbering=False):
        anchor._p.addnext(cloned_paragraph(template_para, text, run_template, keep_numbering=keep_numbering))

    def append_para(text: str, template_para, bold=False, keep_numbering=False):
        p = cloned_paragraph(template_para, text, bold=bold, keep_numbering=keep_numbering)
        body = doc._body._element
        sectPr = body.find(qn("w:sectPr"))
        if sectPr is not None:
            sectPr.addprevious(p)
        else:
            body.append(p)

    if replacements:
        # Replace inside every w:t, including runs wrapped in w:hyperlink, so
        # existing hyperlinks (display text + target) survive replacements.
        for para in doc.paragraphs[:12]:
            for original_text, replacement_text in replacements.items():
                for text_node in para._p.iter(qn("w:t")):
                    if text_node.text and original_text in text_node.text:
                        text_node.text = text_node.text.replace(original_text, replacement_text)

    non_empty = [p for p in doc.paragraphs if p.text.strip()]
    if center_header:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        for para in non_empty[:3]:
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    # Body template must be a real body paragraph, never the centred name
    # header (20pt). Prefer the first substantial Normal paragraph after the
    # header block; fall back to any substantial paragraph.
    header_ids = {id(p) for p in non_empty[:3]}
    body_candidates = [p for p in non_empty if id(p) not in header_ids and len(p.text.strip()) > 25]
    body_template = next((p for p in body_candidates if p.style.name == "Normal"), body_candidates[0] if body_candidates else None)
    if body_template is None:
        body_template = next((p for p in non_empty if id(p) not in header_ids), non_empty[0] if non_empty else None)
    if body_template is None:
        # Very unusual empty DOCX; append to cloned document without inventing source formatting.
        doc.add_paragraph(text="")
        body_template = doc.paragraphs[-1]

    _summary_idx, summary_anchor = find_para(["professional summary", "summary", "profile", "professional profile", "about me", "personal statement"])
    _core_idx, core_anchor = find_para(["core skills and tools", "skills", "technical skills", "key skills", "competencies", "core competencies", "skills & tools", "skills and tools"])
    insertion_anchor = core_anchor or summary_anchor
    insertion_anchor = insertion_anchor or (doc.paragraphs[0] if doc.paragraphs else doc.add_paragraph())

    summary_template = body_template
    if summary_anchor is not None and _summary_idx is not None:
        for following in doc.paragraphs[_summary_idx + 1 :]:
            if following.text.strip():
                summary_template = following
                break

    if insert_repositioning and match_skills:
        re_positioning = (
            f"Targeted re-positioning for {title_company}; emphasises existing evidence for "
            + ", ".join(match_skills[:8])
            + ". No new claims added."
        )
        insert_before(insertion_anchor, re_positioning, summary_template)

    if insert_match_keywords and match_skills and core_anchor is not None:
        match_keyword_text = (
            "Role-relevant matched keywords (already supported in original CV): "
            + ", ".join(match_skills)
        )
        insert_after(core_anchor, match_keyword_text, body_template)
    elif insert_match_keywords and match_skills:
        insert_after(insertion_anchor, "Role-relevant matched keywords (already supported in original CV): " + ", ".join(match_skills), body_template)

    if extra_projects:
        _education_idx, education_anchor = find_para(["education", "academic background", "qualifications"])
        _projects_idx, projects_anchor = find_para(["selected portfolio projects", "projects", "personal projects", "key projects", "portfolio"], startswith=True)
        _project_title_idx, project_title_template = find_para(["british airways reviews dashboard", "nz jobs dashboard", "telco customer churn explorer"], startswith=True)
        project_title_template = project_title_template or projects_anchor or body_template
        # Project body lines clone the master's own bullet template (the first
        # paragraph after an existing project title: List Paragraph, justified,
        # 11pt, with numbering), not the generic body/name template.
        project_body_template = body_template
        if _project_title_idx is not None:
            for following in doc.paragraphs[_project_title_idx + 1 :]:
                if following.text.strip():
                    project_body_template = following
                    break
        inserted_any_project = False
        existing_project_titles = {
            para.text.strip().split("|", 1)[0].strip().lower()
            for para in doc.paragraphs
        }
        for project in extra_projects:
            lines = [str(line).strip() for line in project if str(line).strip()]
            if not lines:
                continue
            project_title_key = lines[0].split("|", 1)[0].strip().lower()
            if project_title_key in existing_project_titles:
                continue   # don't duplicate verified projects already in source
            existing_project_titles.add(project_title_key)
            inserted_any_project = True
            for line_index, line in enumerate(lines):
                if line_index == 0:
                    template = project_title_template
                    keep_numbering = False
                else:
                    template = project_body_template
                    keep_numbering = True
                if education_anchor is not None:
                    insert_before(education_anchor, line, template, keep_numbering=keep_numbering)
                else:
                    append_para(line, template, keep_numbering=keep_numbering)
        # Exactly one blank line after the inserted projects, before Education
        # (matching the master's spacing: no blank between projects, one before
        # the next section heading).
        if inserted_any_project:
            if education_anchor is not None:
                insert_before(education_anchor, "\xa0", project_title_template)
            else:
                append_para("\xa0", project_title_template)

    if append_honest_checks:
        append_para("Honest gap + do not claim list", body_template, bold=True)
        append_para("Verify full JD requirements. No unmet item may be added unless actually true with verified evidence.", body_template)
        if missing_skills:
            append_para("Missing keyword + honest-check items passed by caller:", body_template)
            for item in missing_skills:
                append_para(f"- {item}", body_template)
        else:
            append_para("No keyword gaps detected by repo scan; verify full JD requirements. Separate domain-specific checks, if any, are listed by caller.", body_template)
        append_para("No invented experience, qualifications, metrics, responsibilities, results, or keywords were added. Original master content + ordering are preserved; inserted keywords are only repeats of evidenced keywords.", body_template)

    doc.save(str(out_path))
    return out_path


def find_reference_cover_letters(workspace: str | Path | None = None) -> list[Path]:
    """Find user-provided reference letters in Master CVs without scoring them as CVs."""
    references: list[Path] = []
    seen = set()
    markers = ("cover-letter", "cover letter", "cover_letter", "letter-", "letter_", "letter ")
    for directory in _master_cv_dirs(workspace):
        try:
            for path in sorted(directory.iterdir()):
                if not path.is_file() or path.suffix.lower() != ".docx" or path.name.startswith("~$"):
                    continue
                lowered = path.name.lower()
                if not any(marker in lowered for marker in markers):
                    continue
                if path.name not in seen:
                    seen.add(path.name); references.append(path)
        except Exception:
            continue
    return references


def reference_cover_letter_template(workspace: str | Path | None = None, role_title: str = "", company: str = "") -> Path | None:
    references = find_reference_cover_letters(workspace)
    if not references:
        return None
    role_key = re.sub(r"[^a-z0-9]+", "-", (role_title or "").lower()).strip("-")
    company_key = re.sub(r"[^a-z0-9]+", "-", (company or "").lower()).strip("-")
    for marker in ["basketball-nz", "basketball-new-zealand", "basketball", company_key, role_key]:
        if marker:
            for path in references:
                if marker in path.name.lower():
                    return path
    for path in references:
        if "data-insights-analyst" in path.name.lower():
            return path
    return references[0]


def render_reference_cover_letter_docx(
    reference_docx_path: Path,
    out_path: Path,
    *,
    name: str,
    contact_line: str,
    date_text: str,
    recipient_company: str,
    recipient_location: str = "",
    re_subject: str = "",
    salutation: str = "Dear Hiring Manager,",
    body_paragraphs: list[str],
    closing_sentence: str = "I would welcome a conversation about how my verified experience can contribute to your team. Thank you for considering my application.",
    signoff: str = "Yours sincerely,",
) -> Path:
    """Render letter using user-provided reference DOCX formatting + structure.

    Clones original paragraph/run formatting + page/styles + numbering + fonts.
    Clears only output body content; source reference remains unchanged.
    """
    from copy import deepcopy

    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    reference_docx_path = Path(reference_docx_path); out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reference_docx_path, out_path)
    doc = Document(str(out_path))
    original_paragraphs = list(doc.paragraphs)
    body = doc._body._element
    sectPr_xml = body.find(qn("w:sectPr")); sectPr_copy = deepcopy(sectPr_xml) if sectPr_xml is not None else None
    for child in list(body):
        if child.tag == qn("w:sectPr"):
            continue
        body.remove(child)
    if sectPr_copy is not None and body.find(qn("w:sectPr")) is None:
        body.append(sectPr_copy)

    def template(index: int, fallback_index: int = 0):
        if index < len(original_paragraphs):
            return original_paragraphs[index]
        if fallback_index < len(original_paragraphs):
            return original_paragraphs[fallback_index]
        return original_paragraphs[0] if original_paragraphs else None

    def cloned(template_para, text: str, template_index: int):
        if template_para is None:
            p = OxmlElement("w:p")
        else:
            p = deepcopy(template_para._p)
            for child in list(p):
                if child.tag == qn("w:pPr"):
                    continue
                p.remove(child)
        source_runs = list(template_para.runs) if template_para is not None else []
        base_rPr = source_runs[0]._r.rPr if source_runs else None
        if base_rPr is None and template_para is not None:
            any_run = template_para._p.find(qn("w:r"))
            if any_run is not None:
                base_rPr = any_run.find(qn("w:rPr"))
        # Emails / LinkedIn / GitHub in the contact line become real hyperlinks
        # with correct targets (email -> mailto:<display>, linkedin.com/... ->
        # https://linkedin.com/..., github.com/... -> https://github.com/...).
        _append_runs_with_hyperlinks(p, text, doc, base_rPr=base_rPr)
        return p

    def emit(index: int, text: str, template_index: int | None = None):
        template_para = template(template_index if template_index is not None else index, index)
        p = cloned(template_para, text, index)
        sectPr = body.find(qn("w:sectPr"))
        if sectPr is not None: sectPr.addprevious(p)
        else: body.append(p)

    outputs = [
        (0, name, 0),
        (1, contact_line, 1),
        (2, date_text, 2),
        (3, recipient_company, 3),
        (4, recipient_location, 4),
        (5, re_subject, 5),
        (6, salutation, 6),
    ]
    # Reference formatting uses three body paragraphs; generate exactly three only when supplied content exists.
    paragraphs = [p for p in body_paragraphs if p and p.strip()]
    if len(paragraphs) != 3:
        raise ValueError("render_reference_cover_letter_docx requires exactly three body paragraphs; nothing invented")
    outputs.extend([(7, paragraphs[0], 7), (8, paragraphs[1], 8), (9, paragraphs[2], 9)])
    outputs.extend([(10, closing_sentence, 10), (11, signoff, 11), (12, name, 12)])
    for index, text, template_index in outputs:
        emit(index, text, template_index)

    doc.save(str(out_path)); return out_path



def write_docx_from_markdown(md_text: str, out_path: Path) -> Path:
    """Render markdown-style text to a simple clean DOCX (headings, bullets,
    tables-less). Content unchanged."""
    from docx import Document
    doc = Document()

    def _emit_para(text):
        p = doc.add_paragraph(text)
        return p

    for raw in (md_text or "").split("\n"):
        line = raw.rstrip()
        striped = line.strip()
        if not striped:
            doc.add_paragraph("")
            continue
        if striped.startswith("# "):
            doc.add_heading(striped[2:].strip(), level=0); continue
        if striped.startswith("## "):
            doc.add_heading(striped[3:].strip(), level=1); continue
        if striped.startswith("### "):
            doc.add_heading(striped[4:].strip(), level=2); continue
        if striped.startswith("#### "):
            doc.add_heading(striped[5:].strip(), level=3); continue
        if striped in ("---", "***"):
            doc.add_paragraph(""); continue
        if striped.startswith("- [ ] ") or striped.startswith("- [x] "):
            doc.add_paragraph(striped[6:].strip(), style="List Bullet"); continue
        if striped.startswith(("- ", "* ", "• ")):
            doc.add_paragraph(striped[2:].strip(), style="List Bullet"); continue
        if re.match(r"^\d+\.\s", striped):
            doc.add_paragraph(re.sub(r"^\d+\.\s*", "", striped).strip(), style="List Number"); continue
        if striped.startswith("*") and striped.endswith("*"):
            p = doc.add_paragraph(); r = p.add_run(striped.strip("*")); r.italic = True; continue
        if striped.startswith("**") and striped.endswith("**"):
            p = doc.add_paragraph(); r = p.add_run(striped.strip("*")); r.bold = True; continue
        # inline bold simple
        _emit_para(striped)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def _simple_md_to_html(md_text: str, title="Tailored CV") -> str:
    """Lightweight markdown -> HTML for PDF rendering; no external markdown lib."""
    html_lines = []
    in_list = False
    for raw in (md_text or "").split("\n"):
        s = raw.strip()
        if not s:
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append("<br>")
            continue
        if s in ("---", "***"):
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append("<hr>"); continue
        if s.startswith("# "):
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append(f"<h1>{_esc(s[2:])}</h1>"); continue
        if s.startswith("## "):
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append(f"<h2>{_esc(s[3:])}</h2>"); continue
        if s.startswith("### "):
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append(f"<h3>{_esc(s[4:])}</h3>"); continue
        if s.startswith("#### "):
            if in_list: html_lines.append("</ul>"); in_list = False
            html_lines.append(f"<h4>{_esc(s[5:])}</h4>"); continue
        if s.startswith(("- ", "* ", "• ")) or s.startswith("- [ ] ") or s.startswith("- [x] "):
            if not in_list: html_lines.append("<ul>"); in_list = True
            content = s[2:].strip() if not s.startswith("- [") else s[6:].strip()
            html_lines.append(f"<li>{_inline(content)}</li>"); continue
        if in_list: html_lines.append("</ul>"); in_list = False
        html_lines.append(f"<p>{_inline(s)}</p>")
    if in_list: html_lines.append("</ul>")

    body = "\n".join(html_lines)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{_esc(title)}</title>
<style>
  body {{ font-family: Inter, 'Helvetica Neue', sans-serif; margin: 24px 32px; color:#111; line-height:1.45; }}
  h1 {{ font-size: 22px; margin: 0.4rem 0; }}
  h2 {{ font-size: 15px; margin: 1rem 0 0.4rem; border-bottom: 1px solid #ccc; padding-bottom: 2px; }}
  h3 {{ font-size: 13px; margin: 0.8rem 0 0.3rem; }}
  p {{ font-size: 11px; margin: 0.25rem 0; }}
  li {{ font-size: 11px; margin: 0.15rem 0; }}
  .muted, em, i {{ color:#555; }}
</style></head><body>{body}</body></html>"""


def _esc(s): return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
def _inline(s):
    s = _esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


def render_pdf(md_text: str, out_path: Path, title="Tailored CV") -> Path | None:
    """Render markdown to PDF via headless Chromium print-to-PDF.
    Honestly returns None if Playwright/Chromium/pwlibs unavailable; no
    fabricated PDF claim."""
    html = _simple_md_to_html(md_text, title)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    pwlibs = Path.home() / "venvs" / "pwlibs"
    if pwlibs.is_dir():
        existing = os.environ.get("LD_LIBRARY_PATH", "")
        if str(pwlibs) not in existing.split(":"):
            os.environ["LD_LIBRARY_PATH"] = f"{pwlibs}:{existing}" if existing else str(pwlibs)

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_content(html, wait_until="networkidle")
            page.pdf(
                path=str(out_path),
                format="A4",
                print_background=True,
                margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
            )
            browser.close()
        return out_path
    except Exception:
        return None


def generate_tailored_cv(
    workspace: str | Path,
    role_title: str,
    jd_text: str,
    company: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    master_cv_name: str | None = None,
    output_formats: list[str] | None = None,
    profile: dict | None = None,
    extra_projects: list[list[str]] | None = None,
    remove_projects: list[str] | None = None,
    replacements: dict[str, str] | None = None,
    ats_safe: bool = True,
) -> dict:
    """Full Section 3 tailored CV pipeline for one role.

    Steps: choose master CV; read original; score variants; tailor markdown;
    output markdown + ATS-safe DOCX + selectable-text PDF (issue #6; clean
    single column, standard headings, no tables/text-boxes/graphics); honest
    gaps; preview/diff against the master; no fabricated content. Saves
    outputs under E drive CV and Cover letter when E drive is mounted;
    otherwise workspace CV and Cover letter; NZ_JOB_HUNT_OUTPUT_DIR overrides."""
    workspace = Path(workspace)
    output_formats = output_formats or ["markdown", "docx", "pdf"]
    match_skills = match_skills or _demanded_skills(profile or {}, jd_text)
    # missing skills if not provided
    if missing_skills is None:
        missing_skills = [s for s in match_skills if False]  # unknown; caller can supply
    master_cvs = find_master_cvs(workspace.parent.parent.parent if (workspace.parent.parent.parent / "Master CVs").is_dir() else workspace)

    if master_cv_name:
        chosen = None
        for p in master_cvs:
            if master_cv_name.lower() in p.name.lower():
                chosen = p; break
        chosen = chosen or master_cvs[0] if master_cvs else None
    else:
        rec_name = recommended_cv(role_title, match_skills)
        chosen = None
        for p in master_cvs:
            if rec_name.lower() in p.name.lower():
                chosen = p; break
        chosen = chosen or (master_cvs[0] if master_cvs else None)

    if chosen is None:
        return {"ok": False, "error": "No master CV found in 'Master CVs/'. Add a .docx/.md/.txt master CV.", "variants": []}

    variants = score_variants(profile or {"skills": []}, jd_text, match_skills, workspace)
    tailored = tailor_cv_markdown(chosen, role_title, jd_text, company, match_skills, missing_skills or [])

    safe_name = _safe_filename_component(role_title, 50, "role")
    safe_company = _safe_filename_component(company, 40, "")
    safe_sender = _safe_filename_component((profile or {}).get("name") or "Rahul Bhaskaran", 50, "Candidate")
    base = safe_sender + "-" + safe_name + ("-" + safe_company if safe_company else "")
    out_dir = _output_dir(workspace)

    outputs: dict[str, str] = {}

    if "markdown" in output_formats or "md" in output_formats:
        md_path = out_dir / f"{base}.md"
        md_path.write_text(tailored["markdown"], encoding="utf-8")
        outputs["markdown"] = str(md_path)

    if "docx" in output_formats:
        docx_path = out_dir / f"{base}.docx"
        try:
            if ats_safe:
                # Issue #6: export only what tailoring produced, clean ATS-safe
                # single-column DOCX (no preserved tables/text-boxes/graphics).
                cv_export.build_ats_docx(
                    tailored["markdown"], docx_path,
                    title=f"{role_title} - {company or ''}".strip(" -"),
                )
            elif chosen.suffix.lower() == ".docx":
                project_changes = recommended_project_changes(role_title, company, jd_text)
                selected_extra_projects = project_changes["extra_projects"] if extra_projects is None else extra_projects
                selected_remove_projects = project_changes["remove_projects"] if remove_projects is None else remove_projects
                selected_replacements = dict(project_changes["replacements"] if replacements is None else replacements)
                if replacements is not None:
                    selected_replacements.update(replacements)
                render_docx_preserving_master_format(
                    chosen,
                    docx_path,
                    role_title=role_title,
                    company=company,
                    match_skills=match_skills,
                    missing_skills=missing_skills or [],
                    extra_projects=selected_extra_projects,
                    remove_projects=selected_remove_projects,
                    replacements=selected_replacements,
                )
            else:
                write_docx_from_markdown(tailored["markdown"], docx_path)
            outputs["docx"] = str(docx_path)
        except Exception as exc:
            outputs["docx_error"] = f"DOCX rendering failed honestly; no fake output claimed: {exc}"

    if "pdf" in output_formats:
        pdf_path = out_dir / f"{base}.pdf"
        if ats_safe:
            try:
                cv_export.build_ats_pdf(
                    tailored["markdown"], pdf_path,
                    title=f"{role_title} - {company or ''}".strip(" -"),
                )
                outputs["pdf"] = str(pdf_path)
            except Exception as exc:
                outputs["pdf_error"] = f"ATS-safe selectable-text PDF export failed honestly: {exc}"
        else:
            pdf_result = render_pdf(tailored["markdown"], pdf_path, title=f"{role_title} - {company or ''}".strip(" -"))
            if pdf_result:
                outputs["pdf"] = str(pdf_result)
            else:
                outputs["pdf_error"] = "PDF rendering unavailable (Playwright/Chromium/pwlibs missing); Markdown + DOCX produced; no fake PDF claimed."

    # Versioning
    version_id = save_cv_version(
        workspace,
        role_title=role_title,
        company=company,
        job_url="",
        match_score=None,
        ats_score=None,
        variant=chosen.name,
        source="",
        outputs=outputs,
        honest_gaps=tailored["honest_gaps"],
        notes="Auto-tailored; reorder + reword-light; no fabricated experience.",
    )

    preview = cv_export.preview_diff(read_cv_text(chosen), tailored["markdown"])

    return {
        "ok": True,
        "master_cv": chosen.name,
        "recommended_variant": recommended_cv(role_title, match_skills),
        "variants": variants,
        "outputs": outputs,
        "honest_gaps": tailored["honest_gaps"],
        "match_skills": match_skills,
        "missing_skills": missing_skills or [],
        "markdown": tailored["markdown"],
        "preview": preview,
        "ats_safe": bool(ats_safe),
        "version_id": version_id,
    }


# ---------- Cover letter ----------

def _clean_original_line(line: str) -> str:
    cleaned = re.sub(r"\s+", " ", line or "").strip()
    cleaned = re.sub(r"^[-*•–]\s*", "", cleaned).strip()
    cleaned = re.sub(r"^\d+\.\s*", "", cleaned).strip()
    return cleaned


def _original_cv_lines(original_cv: str) -> list[str]:
    return [_clean_original_line(line) for line in (original_cv or "").split("\n") if _clean_original_line(line)]


def _pick_original_line(original_cv: str, keywords: list[str]) -> str:
    lines = _original_cv_lines(original_cv)
    for keyword in keywords:
        matching = [line for line in lines if _term_in(keyword, line)]
        if matching:
            # Prefer substantive evidence over one-line headings where possible.
            matching.sort(key=lambda line: (len(line) < 25, len(line)))
            return matching[0]
    return ""


def _verified_metric_lines(original_cv: str, max_items: int = 3) -> list[str]:
    lines = _original_cv_lines(original_cv)
    metric_markers = ("%", "+", "more than", "over ", "up to", "100,000", "6,000", "1,300", "5,000", "50+", "100+", "90%", "75%", "3.5 years", "5 years")
    relevance = ("data", "report", "project", "implementation", "delivery", "customer", "client", "student", "record", "review", "analysis", "migration", "automation", "stakeholder", "recommendation", "dashboard", "KPI", "requirement")
    exclude = ("scholarship", "accommodation", "funding", "tuition", "contribution")
    chosen = []
    for line in lines:
        lower = line.lower()
        if any(word in lower for word in exclude):
            continue
        if not any(marker in line or marker in lower for marker in metric_markers):
            continue
        if not any(word in lower for word in relevance) and "%" not in line and "+" not in line:
            continue
        if line not in chosen:
            chosen.append(line)
        if len(chosen) >= max_items:
            break
    return chosen


def _detailed_fit_evidence(original_cv: str, match_skills: list[str], max_items: int = 6) -> list[str]:
    """Return verified original-CV evidence mapped to common job-fit areas."""
    items: list[str] = []
    used: set[str] = set()

    def add(label: str, keywords: list[str], verified_line: str = "") -> None:
        if len(items) >= max_items:
            return
        line = verified_line or _pick_original_line(original_cv, keywords)
        if not line:
            return
        key = _norm(line).lower()
        if key in used:
            return
        used.add(key)
        items.append(f"**{label}:** {line}")

    specs = [
        ("Dashboards + reporting + KPIs", ["dashboard", "KPI", "report", "scorecard", "performance reporting"]),
        ("Data accuracy + quality + governance", ["data quality", "validation", "reconciliation", "accuracy", "integrity", "governance"]),
        ("SQL + analytics tools + Excel", ["SQL", "Excel", "Power BI", "Tableau", "Python", "R", "SAS", "Microsoft Excel"]),
        ("Stakeholder insights + recommendations", ["stakeholder", "communication", "recommendations", "presentation", "decision-making", "business requirements"]),
        ("Project + process + automation delivery", ["project", "implementation", "automation", "process", "migration", "delivery", "improvement"]),
        ("Trends + insights + problem-solving", ["trends", "insights", "problem-solving", "analysis", "forecasting", "patterns"]),
        ("Research + reporting + communication", ["research", "reporting", "communication", "written", "verbal", "presentation"]),
    ]

    # Surface verified keyword matching without treating keyword presence as experience depth.
    for skill in match_skills:
        add(f"Verified match - {skill}", [skill])
        if len(items) >= max_items:
            break

    for label, keywords in specs:
        if len(items) >= max_items:
            break
        add(label, keywords + match_skills[:3])

    for metric_line in _verified_metric_lines(original_cv, max_items=2):
        if len(items) >= max_items:
            break
        add("Verified measurable result", [""], metric_line)

    return items[:max_items]


def _choose_master_cv_for_letter(workspace, role_title: str, match_skills: list[str]):
    try:
        masters = find_master_cvs(workspace) if workspace else find_master_cvs()
    except Exception:
        masters = []
    if not masters:
        return None
    recommended = recommended_cv(role_title, match_skills)
    for path in masters:
        if recommended.lower() in path.name.lower():
            return path
    for path in masters:
        if path.suffix.lower() == ".docx":
            return path
    return masters[0]


def generate_cover_letter(
    role_title: str,
    company: str,
    jd_text: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    evidence_lines: list[dict] | None = None,
    recruiter_name: str = "",
    tone: str = "professional",
    length: str = "standard",   # short | standard | long
    sender_name: str = "Rahul Bhaskaran",
    sender_location: str = "",
    workspace: str | Path | None = None,
    save_version: bool = True,
) -> dict:
    """Generate a detailed, verified-evidence cover letter.

    No invented experience, qualifications, metrics, responsibilities, results,
    industry background, or claims. A “why I am a good fit” section maps JD
    needs to original CV/profile evidence; unmet items stay explicitly
    unproven. Professional + DOCX outputs are saved in ``CV and Cover letter``
    when ``workspace`` is supplied.
    """
    match_skills = match_skills or []
    missing_skills = missing_skills or []
    evidence_lines = evidence_lines or []
    company_disp = company or "the organisation"
    recruiter_salutation = f"Dear {recruiter_name}" if recruiter_name else f"Dear {company_disp} hiring team"

    profile: dict = {}
    if workspace:
        profile_path = Path(workspace) / "profile.json"
        try:
            profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
        except Exception:
            profile = {}

    if not sender_location:
        if "wellington" in (jd_text or "").lower():
            sender_location = "Wellington, New Zealand"
        else:
            sender_location = profile.get("location") or "Auckland, New Zealand"

    chosen_master = _choose_master_cv_for_letter(workspace, role_title, match_skills)
    original_cv = read_cv_text(chosen_master) if chosen_master else ""
    source_text = original_cv + "\n" + json.dumps(profile or {}, ensure_ascii=False)

    verified_match_skills = []
    for skill in match_skills:
        if _term_in(str(skill), source_text) or any(
            _norm(str(e.get("snippet", ""))) and _term_in(str(skill), str(e.get("snippet", "")))
            for e in evidence_lines
        ):
            verified_match_skills.append(str(skill))
    match_skills = verified_match_skills if source_text.strip() else [str(s) for s in match_skills]

    if length == "short":
        max_fit_items = 3
    elif length == "long":
        max_fit_items = 9
    else:
        max_fit_items = 6

    tone_open = {
        "professional": "I am writing to express my interest in",
        "warm": "I am very interested in",
        "concise": "I would like to apply for",
        "enthusiastic": "I am keen to contribute to",
    }.get(tone, "I am writing to express my interest in")

    match_phrase = ""
    if match_skills:
        match_phrase = "My verified background includes relevant experience in " + ", ".join(match_skills[:10]) + "."

    bridge = ""
    if missing_skills:
        bridge = (
            "I note the following listed requirements are not yet evidenced in my CV; "
            "I would not claim them. Where appropriate I am willing to discuss my learning plan or transferable evidence: "
            + ", ".join(missing_skills[:8]) + "."
        )

    fit_evidence = _detailed_fit_evidence(original_cv, match_skills, max_items=max_fit_items)

    evidence_snippets = []
    for skill in match_skills[:max_fit_items]:
        original_line = _pick_original_line(original_cv, [skill])
        if original_line:
            evidence_snippets.append(f"- **{skill}:** {original_line}")
    if not evidence_snippets:
        for evidence in evidence_lines[:max_fit_items]:
            if not evidence.get("matched"):
                continue
            skill = _norm(evidence.get("skill", "")) or "Verified match"
            if _term_in(skill, source_text):
                evidence_snippets.append(f"- **{skill}:** original CV/profile match; verify accuracy + recency.")
    if not evidence_snippets:
        evidence_snippets = ["- (no matching evidence lines found; check CV; nothing invented)"]

    intro = (
        f"{tone_open} the {role_title} role at {company_disp}. "
        + (match_phrase or "My CV contains relevant verified experience; nothing unsupported is claimed here.")
    )
    body_paras = [intro]
    body_paras.append(
        "**Why I am a good fit**\n\n"
        + ("\n".join(f"- {item}" for item in fit_evidence) if fit_evidence else "- No verified matching evidence was found; check original CV/profile before sending; nothing invented.")
    )

    # Conditional role-fit statement uses only verified themes already supported above.
    verified_themes = []
    for check_term, label in [
        ("dashboard", "dashboards + reporting"),
        ("KPI", "KPIs + performance measures"),
        ("data quality", "data accuracy + quality"),
        ("validation", "validation + reconciliation"),
        ("stakeholder", "stakeholder communication"),
        ("recommendations", "evidence-based recommendations"),
        ("automation", "automation + process improvement"),
        ("project", "project delivery"),
    ]:
        if _term_in(check_term, original_cv + "\n" + source_text):
            verified_themes.append(label)
    if verified_themes:
        body_paras.append(
            "For this role, my strongest transferable contribution is "
            + ", ".join(verified_themes[:6])
            + ". These are verified themes in my CV, not assumed experience inside this organisation."
        )

    if bridge:
        body_paras.append(bridge)
    body_paras.append("I would welcome a conversation about how my verified experience fits your team's needs. Thank you for considering my application.")

    letter_md = f"""{sender_name}
{sender_location}

{date.today().isoformat()}

{recruiter_salutation},

{(chr(10) + chr(10)).join(body_paras)}

Kind regards,
{sender_name}

---

*Honest check - please verify before sending. Nothing below is claimed as done; it lists what cannot be claimed. No invented experience, qualifications, metrics, responsibilities, results, or industry background.*

**Cannot claim (not evidenced in CV/profile; matching job keywords not your experience):**
{chr(10).join('- ' + s for s in missing_skills) if missing_skills else '- (no keyword gaps detected; verify full JD requirements; verify domain-specific claims separately)'}

**Evidence references used** (from original CV/profile; verify accuracy + recency + wording):
{chr(10).join(evidence_snippets) if evidence_snippets else '- (no matching evidence lines found; check CV)'}

**Requirements matching + honest gaps:**
{chr(10).join('- Verified match: ' + s for s in match_skills[:20]) if match_skills else '- No verified keyword matches supplied.'}
{chr(10).join('- Not evidenced / do not claim: ' + s for s in missing_skills[:20]) if missing_skills else '- No repo keyword gaps supplied; verify full JD requirements + domain-specific claims.'}
"""

    outputs: dict[str, str] = {}
    version_id = None
    if workspace:
        output_dir = _output_dir(workspace)
        safe_name = _safe_filename_component(role_title, 50, "role")
        safe_company = _safe_filename_component(company, 40, "")
        safe_sender = _safe_filename_component(sender_name or profile.get("name") or "Rahul Bhaskaran", 50, "Candidate")
        letter_base = safe_sender + "-" + safe_name + ("-" + safe_company if safe_company else "") + "-cover-letter"
        md_path = output_dir / f"{letter_base}.md"
        docx_path = output_dir / f"{letter_base}.docx"
        md_path.write_text(letter_md, encoding="utf-8")
        outputs["markdown"] = str(md_path)
        try:
            reference_template = reference_cover_letter_template(workspace, role_title=role_title, company=company)
            if reference_template is not None:
                contact_parts = [sender_location]
                contact_parts.extend(str(profile[key]) for key in ["phone", "email", "linkedin", "portfolio"] if profile.get(key))
                contact_line = " | ".join(part for part in contact_parts if part)

                def plain(text: str) -> str:
                    return re.sub(r"[*_`]", "", text or "").strip()

                fit_brief = " ".join(plain(item) for item in fit_evidence[:3])
                if not fit_brief and verified_themes:
                    fit_brief = "My verified transferable contribution includes " + ", ".join(verified_themes[:5]) + "."
                if not fit_brief:
                    fit_brief = "No verified matching evidence was found; check original CV/profile before sending; nothing invented."

                evidence_paragraph = "Why I am a good fit: " + fit_brief
                if verified_themes:
                    evidence_paragraph += " Verified transferable themes include " + ", ".join(verified_themes[:6]) + "."
                honest_paragraph = bridge or "My claims are limited to verified CV/profile evidence; unmet JD requirements are not presented as experience."
                reference_paragraphs = [intro, evidence_paragraph, honest_paragraph]

                recipient_location = ""
                if re.search(r"\bwellington\b", jd_text or "", re.I):
                    recipient_location = "Wellington Central, Wellington" if re.search(r"wellington central", jd_text or "", re.I) else "Wellington"
                elif re.search(r"\bauckland\b", jd_text or "", re.I):
                    recipient_location = "Auckland"

                render_reference_cover_letter_docx(
                    reference_template,
                    docx_path,
                    name=sender_name or profile.get("name") or "Rahul Bhaskaran",
                    contact_line=contact_line,
                    date_text=date.today().strftime("%-d %B %Y"),
                    recipient_company=company_disp,
                    recipient_location=recipient_location,
                    re_subject="Re: " + (role_title or "Application"),
                    salutation=recruiter_salutation + ",",
                    body_paragraphs=reference_paragraphs,
                    signoff="Yours sincerely,",
                )
            else:
                write_docx_from_markdown(letter_md, docx_path)
            outputs["docx"] = str(docx_path)
        except Exception as exc:
            outputs["docx_error"] = f"DOCX rendering failed honestly; Markdown produced; no fake output claimed: {exc}"
        outputs["output_dir"] = str(output_dir)

    if save_version and workspace:
        version_id = save_letter_version(
            workspace,
            role_title=role_title,
            company=company,
            letter_md=letter_md,
            tone=tone,
            length=length,
            match_skills=match_skills,
            missing_skills=missing_skills,
        )

    return {
        "letter_md": letter_md,
        "version_id": version_id,
        "honest_cannot_claim": missing_skills,
        "tone": tone,
        "length": length,
        "outputs": outputs,
    }



def save_letter_version(workspace, role_title, company, letter_md, tone, length, match_skills, missing_skills) -> str:
    ws = Path(workspace); ws.mkdir(parents=True, exist_ok=True)
    p = ws / "letter_versions.json"
    versions = []
    if p.exists():
        try: versions = json.loads(p.read_text(encoding="utf-8"))
        except Exception: versions = []
    vid = "L" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    versions.append({
        "id": vid, "created_at": datetime.now(timezone.utc).isoformat(),
        "role_title": role_title, "company": company, "tone": tone, "length": length,
        "match_skills": match_skills, "missing_skills": missing_skills, "letter_md": letter_md,
    })
    p.write_text(json.dumps(versions, indent=2), encoding="utf-8")
    return vid


# ---------- ATS keyword optimiser ----------

def ats_keyword_optimiser(cv_text: str, jd_text: str, profile: dict | None = None, match_skills=None, missing_skills=None) -> dict:
    """Keyword coverage per CV section + missing required keywords; honest
    caveat that keyword presence doesn't prove experience; nothing
    fabricated."""
    profile = profile or {}
    demanded = match_skills or _demanded_skills(profile, jd_text or "")
    missing_from_cv = missing_skills or [s for s in demanded if not _term_in(s, cv_text or "")]

    # per-section
    sections = extract_cv_sections(cv_text or "")
    coverage = []
    for kw in demanded:
        in_sections = [name for name, sec in sections.items() if _term_in(kw, sec or "")]
        coverage.append({
            "keyword": kw,
            "in_cv": bool(in_sections),
            "sections": in_sections,
            "in_jd_required": _term_in(kw, jd_text[:jd_text.lower().find("preferred") if "preferred" in jd_text.lower() else len(jd_text)] if jd_text else ""),
        })

    in_cv = sum(1 for c in coverage if c["in_cv"])
    total = len(coverage)
    pct = round(in_cv / total * 100, 1) if total else None

    return {
        "keyword_coverage_percent": pct,
        "total_keywords": total,
        "keywords_in_cv": in_cv,
        "coverage": coverage[:30],
        "missing_required_keywords": list(dict.fromkeys(missing_from_cv))[:30],
        "section_coverage": {name: sum(1 for c in coverage if name in c["sections"]) for name in sections},
        "honest_caveat": "Keyword presence improves ATS matching but cannot substitute for verified experience. Do not insert keywords you cannot evidence.",
    }


# ---------- CV versioning ----------

def _versions_path(workspace) -> Path:
    return Path(workspace) / "cv_versions.json"


def save_cv_version(
    workspace, role_title="", company="", job_url="", match_score=None, ats_score=None,
    variant="", source="", outputs=None, honest_gaps=None, notes="",
) -> str:
    ws = Path(workspace); ws.mkdir(parents=True, exist_ok=True)
    p = _versions_path(ws)
    versions = []
    if p.exists():
        try: versions = json.loads(p.read_text(encoding="utf-8"))
        except Exception: versions = []
    vid = "V" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    versions.append({
        "id": vid, "created_at": datetime.now(timezone.utc).isoformat(),
        "role_title": role_title, "company": company, "job_url": job_url,
        "match_score": match_score, "ats_score": ats_score, "variant": variant,
        "source": source, "outputs": outputs or {}, "honest_gaps": honest_gaps or [], "notes": notes,
    })
    p.write_text(json.dumps(versions, indent=2), encoding="utf-8")
    return vid


def list_cv_versions(workspace) -> list[dict]:
    p = _versions_path(workspace)
    if not p.exists(): return []
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return []


def cv_performance(df_or_versions, key="variant", outcome_col="Status") -> dict:
    """Which variant performs best per source/role based on real outcomes;
    honest insufficient data. Accepts tracker df OR versions list."""
    positive = {"interview", "offer", "applied", "submitted", "rejected"}  # 'rejected' still got response
    # 'applied-no-response' separate in tracker not modelled; honest simple
    if isinstance(df_or_versions, list):
        versions = df_or_versions
        if not versions:
            return {"available": False, "reason": "no CV versions", }
        # versions have outcomes only if recorded
        outcomes = [v for v in versions if v.get("outcome")]
        if len(outcomes) < 3:
            return {"available": False, "reason": "not enough real outcomes recorded on CV versions", "n_versions": len(versions)}
        pos = [v for v in outcomes if str(v.get("outcome","")).lower() in positive]
        by = {}
        for v in outcomes:
            k = v.get(key, "unknown")
            by.setdefault(k, {"n": 0, "pos": 0})
            by[k]["n"] += 1
            if v in pos: by[k]["pos"] += 1
        table = [{"group": k, **vals, "rate": vals["pos"]/vals["n"]} for k, vals in by.items()]
        table.sort(key=lambda x: x["rate"], reverse=True)
        return {"available": True, "by": table}

    df = df_or_versions
    if df is None or len(df) == 0:
        return {"available": False, "reason": "no tracker data"}
    status = df.get(outcome_col, __import__("pandas").Series(dtype="object")).fillna("").astype(str).str.lower().str.strip()
    applied = df[status.isin(["submitted","applied","interview","offer","rejected","unconfirmed"])]
    if len(applied) < 3:
        return {"available": False, "reason": f"need >=3 real applications; currently {len(applied)}", "n_applications": int(len(applied))}
    responded = applied[status[applied.index].isin(["interview","offer","rejected","unconfirmed"])]

    def _variant(row):
        return str(row.get("Resume Used", "") or row.get("CV Variant", "") or row.get("Variant", "") or "unknown").strip() or "unknown"

    by = {}
    for idx, row in applied.iterrows():
        k = _variant(row)
        by.setdefault(k, {"n": 0, "responses": 0})
        by[k]["n"] += 1
        if idx in responded.index:
            by[k]["responses"] += 1
    table = [{"group": k, **v, "response_rate": v["responses"]/v["n"]} for k, v in by.items() if k != "unknown"]
    table.sort(key=lambda x: x["response_rate"], reverse=True)
    return {"available": bool(table), "by_variant": table, "note": "Real tracker outcomes only; no synthetic data."}


# ---------- Interview prep + recruiter outreach + follow-up ----------

def interview_prep(
    role_title: str,
    company: str,
    jd_text: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    evidence_lines: list[dict] | None = None,
    profile_text: str = "",
) -> dict:
    match_skills = match_skills or []
    missing_skills = missing_skills or []
    evidence_lines = evidence_lines or []
    company_disp = company or "the company"

    likely_questions = [
        f"Can you walk through a recent project where you used {s}?" for s in match_skills[:6]
    ] + [
        f"Tell us about a time you addressed a gap or learned {s}." for s in missing_skills[:4]
    ] + [
        f"Why are you interested in this {role_title} role at {company_disp}?",
        "Describe a complex stakeholder request you turned into a delivered solution.",
        "Tell us about a data quality or reporting issue you diagnosed and fixed.",
        "How do you prioritise competing requests with limited time?",
        "Give an example of improving a process, report, or dashboard.",
        "What questions would you ask us in the first 30 days?",
    ]

    competency_checklist = [
        "Evidence for each matched skill with concrete examples",
        "Recent relevant experience (role + context + responsibility)",
        "Measurable outcomes ONLY where you have verified real numbers",
        "Stakeholder + communication examples",
        "Technical + business understanding balance",
        "Clear STAR structure per answer",
        "Honest bridging for missing requirements",
        "Company research + role understanding",
        "Questions to ask interviewer",
    ]

    star_stories = []
    for e in (evidence_lines or [])[:8]:
        skill = e.get("skill", "relevant skill")
        snippet = (e.get("snippet", "") or "").strip()[:180] if e.get("matched") else ""
        star_stories.append({
            "competency": skill,
            "situation": snippet or "[Your real situation - which project/team/context?]",
            "task": "[What were you responsible for achieving?]",
            "action": snippet or "[What YOU specifically did, with real tools + steps?]",
            "result": "[Your real measurable result if you have one - do not invent; otherwise say what changed qualitatively]",
            "evidence_source": e.get("source", ""),
            "honest_placeholder": not e.get("matched"),
        })
    if not star_stories:
        star_stories.append({
            "competency": match_skills[0] if match_skills else "core competency",
            "situation": "[real project + context]", "task": "[responsibility]",
            "action": "[actions you took]", "result": "[real outcome; don't invent]", "honest_placeholder": True,
        })

    company_research = []
    # Only facts found in JD; honestly note external research not performed
    if company: company_research.append(f"Company name in ad: {company}")
    # extract bullets about company in JD
    for marker in ["about us", "about the company", "we are", "our mission", "our values"]:
        m = re.search(marker + r"[^.\n]{0,180}", jd_text or "", re.I)
        if m: company_research.append(m.group(0).strip()[:200])
    if not company_research:
        company_research.append("No external company research performed; review company website + NZ registry + recent news + Glassdoor + LinkedIn yourself. Honest: not invented.")

    honest_gaps = [f"{s}: not evidenced; prepare honest bridging + learning plan; don't claim." for s in missing_skills[:10]] or ["No keyword gaps from scan; verify full JD requirements."]

    return {
        "likely_questions": likely_questions[:25],
        "competency_checklist": competency_checklist,
        "star_stories": star_stories,
        "company_research_summary": company_research,
        "honest_gaps": honest_gaps,
        "prep_questions_to_ask": [
            "What does success in this role look like in 30/60/90 days?",
            "What tools + processes does the team use today?",
            "What are the biggest data quality / reporting challenges?",
            "How does work flow from stakeholders to delivery?",
            "What training + support are available?",
        ],
    }


def recruiter_outreach(
    role_title: str,
    company: str,
    recruiter_name: str = "",
    match_skills: list[str] | None = None,
    url: str = "",
    stage: str = "initial",   # initial | follow_up | interview | after_interview
    sender_name: str = "Rahul Bhaskaran",
    sender_location: str = "Auckland, New Zealand",
    days_since_last_contact: int | None = None,
) -> dict:
    match_skills = match_skills or []
    contact = recruiter_name or "there"
    company_disp = company or "your team"
    match_phrase = ", ".join(match_skills[:6]) if match_skills else "relevant analytics + reporting + application support experience"

    if stage == "follow_up":
        subject = f"Following up - {role_title}"
        body = (
            f"Dear {contact},\n\nI wanted to follow up on my application for the {role_title} role at {company_disp}"
            + (f" which I shared on {days_since_last_contact} day(s) ago" if days_since_last_contact else "")
            + f". I remain very interested; my relevant skills include {match_phrase}.\n\n"
            "Happy to provide anything further. Best regards,\n" + sender_name
        )
    elif stage == "interview":
        subject = f"Interview confirmation - {role_title}"
        body = f"Dear {contact},\n\nThank you for the interview invitation for {role_title}. I confirm my availability and look forward to discussing my fit.\n\nBest regards,\n" + sender_name
    elif stage == "after_interview":
        subject = f"Thank you - {role_title} interview"
        body = f"Dear {contact},\n\nThank you for the conversation about {role_title}. I appreciated learning more about {company_disp} and remain interested in contributing. I would welcome any next steps.\n\nBest regards,\n" + sender_name
    else:
        subject = f"Application - {role_title}"
        body = (
            f"Dear {contact},\n\nI am interested in the {role_title} role at {company_disp}. "
            f"My relevant skills include {match_phrase}. CV attached.\n\nBest regards,\n{sender_name}\n{sender_location}"
        )

    linkedin_draft = (
        f"Hi {contact} - I recently applied for {role_title}"
        + (f" at {company_disp}" if company_disp else "")
        + f". My relevant skills include {match_phrase}. "
        + (f"Role link: {url}\n" if url else "")
        + "Would welcome a brief chat if useful."
    )

    follow_up_schedule = [
        {"day_offset": 3, "stage": "follow_up", "note": "Polite follow-up if no acknowledgement"},
        {"day_offset": 7, "stage": "follow_up", "note": "Second gentle follow-up with one extra relevant point"},
        {"day_offset": 14, "stage": "follow_up", "note": "Final check-in; keep tone light"},
    ]
    today = date.today()
    schedule_dated = [{"date": (today + timedelta(days=s["day_offset"])).isoformat(), **s} for s in follow_up_schedule]

    return {
        "email_draft": {"subject": subject, "body": body},
        "linkedin_draft": linkedin_draft,
        "follow_up_schedule": schedule_dated,
        "honest_note": "Drafts only; no messages are sent; verify accuracy + tone; no pressure + no misrepresentation; follow employer + platform rules.",
    }


# ---------- Profile auto-update ----------

COMMON_SKILLS = [
    "SQL","Python","R","Tableau","Power BI","Excel","Git","GitHub","Statistics","Jira","Agile","Pandas","NumPy","Plotly","Streamlit","Selenium","Openpyxl",
    "SAP","Dynamics 365","NetSuite","ServiceNow","Workday","SharePoint","Office 365","Microsoft Teams","Salesforce","CRM","ERP",
    "Data analysis","Reporting","Dashboard","ETL","ELT","Data quality","Data modelling","Forecasting","Visualisation","Visualization","Stakeholder engagement","Project management","Requirements gathering","UAT","Training","Implementation","Data migration","Azure","AWS","Snowflake","Databricks","dbt","Spark","Machine learning","Forecasting","KPI","Metrics","Business analysis","Solution design","Change management","Business intelligence","Analytics","Insights","PowerShell","Bash","SQL Server","PostgreSQL","MySQL","MongoDB","API","REST","JSON","XML","HTML","CSS","JavaScript","TypeScript","Vue","React","Figma","Confluence","Asana","Trello","Slack","Outlook","PowerPoint","Word",
]


def suggested_profile_updates(profile: dict, workspace: str | Path | None = None) -> dict:
    """Suggest profile additions extracted from master CVs + scanned JDs;
    explicit approval required to apply; nothing auto-written."""
    cv_text = ""
    for p in find_master_cvs(workspace):
        cv_text += "\n" + read_cv_text(p)

    current_skills = {str(s).lower() for s in (profile.get("skills") or [])}
    current_titles = {str(t).lower() for t in (profile.get("target_titles") or [])}

    # skills mentioned in CVs
    detected = []
    for skill in COMMON_SKILLS:
        if _term_in(skill, cv_text) and skill.lower() not in current_skills:
            detected.append(skill)
    detected = sorted(set(detected))

    # target titles from CV header lines + filenames
    suggested_titles = []
    title_variants = ["Data Analyst","Business Analyst","Business Intelligence Analyst","Reporting Analyst","Analytics Consultant","Application Specialist","Application Support Analyst","Systems Analyst","Technical Business Analyst","Implementation Consultant","Implementation Specialist","Insights Analyst","Operations Analyst","Project Analyst"]
    for t in title_variants:
        if _term_in(t, cv_text) and t.lower() not in current_titles:
            suggested_titles.append(t)
    # from master CV filenames
    for p in find_master_cvs(workspace):
        for t in title_variants:
            if t.replace(" ", "-").lower() in p.name.lower() and t.lower() not in current_titles:
                suggested_titles.append(t)
    suggested_titles = sorted(set(suggested_titles))

    return {
        "suggested_skills_to_add": detected,
        "suggested_target_titles_to_add": suggested_titles,
        "current_skills_count": len(current_skills),
        "current_target_titles": list(profile.get("target_titles") or []),
        "note": "Suggestions extracted from master CVs + common vocabulary. Nothing auto-applied; approval required; don't add skills you can't evidence.",
        "removals": [],  # honest: can't suggest removing what user listed
    }


def apply_profile_update(profile_path, suggested_skills=None, suggested_titles=None, approved: bool = False) -> dict:
    """Apply approved suggestions to profile.json. Requires approved=True."""
    if not approved:
        return {"applied": False, "reason": "approval required (approved=True)"}
    p = Path(profile_path)
    profile = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    skills = list(profile.get("skills") or [])
    titles = list(profile.get("target_titles") or [])
    known_skills = {s.lower() for s in skills}
    known_titles = {t.lower() for t in titles}
    added_skills = [s for s in (suggested_skills or []) if s.lower() not in known_skills]
    added_titles = [t for t in (suggested_titles or []) if t.lower() not in known_titles]
    profile["skills"] = skills + added_skills
    profile["target_titles"] = titles + added_titles
    p.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return {"applied": True, "added_skills": added_skills, "added_target_titles": added_titles}
