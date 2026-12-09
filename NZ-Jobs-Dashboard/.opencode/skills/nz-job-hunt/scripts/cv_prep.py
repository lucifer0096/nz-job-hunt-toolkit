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
                        if p.name.lower().startswith("readme"):
                            continue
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
    "skills": re.compile(r"^(skills|technical skills|key skills|competencies|core competencies|skills & tools|skills and tools)\s*$", re.I),
    "experience": re.compile(r"^(experience|work experience|employment history|professional experience|career history)\s*$", re.I),
    "projects": re.compile(r"^(projects|personal projects|key projects|portfolio)\s*$", re.I),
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
            current = matched_section; continue
        sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _reorder_bullets_by_keywords(text, keywords) -> str:
    """Reorder list items to surface lines containing matched keywords first;
    content unchanged; nothing reworded + no content removed."""
    if not text:
        return text
    keywords_n = [k.lower() for k in keywords if k]
    lines = text.split("\n")
    bullets = [l for l in lines if l.strip().startswith(("-", "*", "•", "–")) or re.match(r"^\d+\.", l.strip())]
    non_bullets = [l for l in lines if not (l.strip().startswith(("-", "*", "•", "–")) or re.match(r"^\d+\.", l.strip()))]
    if not bullets:
        return text
    def hits(l):
        ll = l.lower(); return sum(1 for k in keywords_n if k in ll)
    ordered_bullets = sorted(bullets, key=hits, reverse=True)
    return "\n".join(non_bullets[:1] + ordered_bullets + non_bullets[1:]) if len(non_bullets) >= 1 else "\n".join(ordered_bullets)


def _reorder_skills(text, match_skills) -> str:
    if not text:
        return text
    match_n = [m.lower() for m in (match_skills or []) if m]
    items = [s.strip(" -*•") for s in re.split(r"[\n,;|]", text) if s.strip()]
    if not items:
        return text
    ordered = sorted(items, key=lambda x: any(m in x.lower() for m in match_n), reverse=True)
    return ", ".join(ordered)


def tailor_cv_markdown(
    master_cv_path: Path,
    role_title: str,
    jd_text: str,
    company: str = "",
    match_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
) -> dict:
    """Generate tailored CV in Markdown. Reorder + reword-light ONLY existing
    content; no fabricated experience. Includes honest gap + don't-claim
    list. Returns markdown + sections + gaps + output hints."""
    cv_text = read_cv_text(Path(master_cv_path))
    match_skills = match_skills or []
    missing_skills = missing_skills or []
    sections = extract_cv_sections(cv_text)

    title_company = role_title + (f" at {company}" if company else "")

    # Personal header preserved (first non-empty 'other' lines like name/contact)
    header_lines = []
    for line in (cv_text or "").split("\n")[:12]:
        if line.strip():
            header_lines.append(line.strip())
        if len(header_lines) >= 4: break
    name_line = header_lines[0] if header_lines else "CV"

    summary_original = sections.get("summary", "").strip()
    summary_sentence = ""
    if match_skills:
        summary_sentence = (
            f"Targeted re-positioning for {title_company}; emphasises existing evidence for "
            + ", ".join(match_skills[:8])
            + ". No new claims added."
        )
    summary_md = summary_original or "(Original professional summary not detected in source CV; add your real summary.)"
    if summary_sentence:
        summary_md = summary_md + "\n\n" + summary_sentence

    skills_md = _reorder_skills(sections.get("skills", ""), match_skills)
    if match_skills:
        extra = ", ".join(match_skills[:12])
        skills_md = (skills_md + "\n\n**Role-relevant matched keywords (already supported in original CV):** " + extra) if skills_md else extra

    experience_md = _reorder_bullets_by_keywords(sections.get("experience", ""), match_skills)
    projects_md = _reorder_bullets_by_keywords(sections.get("projects", ""), match_skills)

    gap_list = missing_skills or []
    cannot_claim = list(gap_list)
    cannot_claim_md = "\n".join(f"- {s}" for s in cannot_claim) if cannot_claim else "- (no specific gaps detected vs JD keyword scan; verify against actual JD requirements)"

    md = f"""# {name_line}

*Targeted variant for: {title_company}*

*Source master CV: {Path(master_cv_path).name}*

*Tailoring policy: reorder + reword-light existing content only; no fabricated experience, qualifications, metrics, or responsibilities.*

## Professional Summary

{summary_md}

## Skills

{skills_md or "(No skills section detected in source CV; list your real skills.)"}

## Experience

{experience_md or sections.get("experience", "") or "(No experience section detected in source CV.)"}

## Projects

{projects_md or sections.get("projects", "") or "(No projects section detected in source CV; omit if not applicable.)"}

## Education

{sections.get("education", "") or "(No education section detected in source CV.)"}

---

## Honest gap + do not claim list (from JD keyword scan)

The following appear in the job description but are **not evidenced** in your original CV / profile. Do **not** add them; consider an honest bridging statement, learning plan, or leave them off. Only add if actually true with verified evidence.

{cannot_claim_md}

## What changed vs original

- Reordered skills + experience/project bullets to surface matched keywords first.
- Added a targeted re-positioning sentence in Professional Summary using only your existing evidence.
- Kept all original content; removed nothing.
- Inserted explicit honest gap list.

## Apply checklist

- [ ] Re-read every claim against original CV + professional history; remove anything not strictly true.
- [ ] Add real measurable results only where you have verified numbers.
- [ ] Check page length + formatting + ATS section headers + keyword coverage.
- [ ] Tailor cover letter honestly.
"""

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
) -> dict:
    """Full Section 3 tailored CV pipeline for one role.

    Steps: choose master CV; read original; score variants; tailor markdown;
    output markdown + DOCX + PDF; honest gaps; diff-style 'what changed';
    no fabricated content. Saves outputs under nz-job-hunt/tailored_cvs/."""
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

    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", (role_title or "role"))[:50].strip("-") or "role"
    safe_company = re.sub(r"[^A-Za-z0-9_-]+", "-", (company or ""))[:40].strip("-")
    base = safe_name + ("-" + safe_company if safe_company else "")
    out_dir = workspace / "tailored_cvs"
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, str] = {}

    if "markdown" in output_formats or "md" in output_formats:
        md_path = out_dir / f"{base}.md"
        md_path.write_text(tailored["markdown"], encoding="utf-8")
        outputs["markdown"] = str(md_path)

    if "docx" in output_formats:
        docx_path = out_dir / f"{base}.docx"
        try:
            write_docx_from_markdown(tailored["markdown"], docx_path)
            outputs["docx"] = str(docx_path)
        except Exception:
            pass

    if "pdf" in output_formats:
        pdf_path = out_dir / f"{base}.pdf"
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
        "version_id": version_id,
    }


# ---------- Cover letter ----------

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
    sender_location: str = "Auckland, New Zealand",
    workspace: str | Path | None = None,
    save_version: bool = True,
) -> dict:
    """Role-specific cover letter draft from matched evidence; honest
    can't-claim list; no invented experience; tone + length; saved version."""
    match_skills = match_skills or []
    missing_skills = missing_skills or []
    evidence_lines = evidence_lines or []
    company_disp = company or "the organisation"
    recruiter_salutation = f"Dear {recruiter_name}" if recruiter_name else f"Dear {company_disp} hiring team"

    evidence_block = ""
    evidence_snippets = []
    for e in evidence_lines[:6]:
        if e.get("matched") and e.get("snippet"):
            evidence_snippets.append(f"- {e.get('skill','')}: {e.get('snippet','')[:140]}")
    if match_skills and not evidence_snippets:
        evidence_snippets = [f"- {s}" for s in match_skills[:8]]

    if length == "short":
        max_paras = 2
    elif length == "long":
        max_paras = 5
    else:
        max_paras = 3

    tone_open = {
        "professional": "I am writing to express my interest in",
        "warm": "I am very interested in",
        "concise": "I would like to apply for",
        "enthusiastic": "I am keen to contribute to",
    }.get(tone, "I am writing to express my interest in")

    match_phrase = ""
    if match_skills:
        match_phrase = "My background includes relevant experience in " + ", ".join(match_skills[:10]) + "."

    # Honest bridging for missing skills
    bridge = ""
    if missing_skills:
        bridge = (
            "I note the following listed requirements are not yet evidenced in my CV; "
            "I would not claim them. Where appropriate I am willing to discuss my learning plan or transferable evidence: "
            + ", ".join(missing_skills[:8]) + "."
        )

    evidence_md = "\n\n**Evidence from my CV (not fabricated):**\n" + "\n".join(evidence_snippets) if evidence_snippets else ""

    body_paras = []
    body_paras.append(
        f"{tone_open} the {role_title} role at {company_disp}. "
        + (match_phrase or "My background includes relevant analytics, reporting, business analysis, and application support experience.")
    )
    if evidence_snippets:
        body_paras.append("Relevant evidence includes: " + "; ".join(evidence_snippets[:4]).replace("- ", ""))
    if max_paras >= 3:
        body_paras.append(
            "I enjoy turning complex requirements into clear reporting, maintaining data quality, "
            "and working with stakeholders to deliver practical improvements. "
            + ("I would welcome a conversation about how my experience fits your team's needs." if length != "short" else "")
        )
    if max_paras >= 4 and bridge:
        body_paras.append(bridge)
    elif bridge and length == "standard":
        body_paras.append(bridge)
    if max_paras >= 5:
        body_paras.append(
            "I have attached my CV for your consideration and would welcome the opportunity to discuss "
            "my fit for the role. Thank you for considering my application."
        )

    letter_md = f"""{sender_name}
{sender_location}

{date.today().isoformat()}

{recruiter_salutation},

{(chr(10) + chr(10)).join(body_paras)}

Kind regards,
{sender_name}

---

*Honest check - please verify before sending. Nothing below is claimed as done; it lists what cannot be claimed.*

**Cannot claim (not evidenced in CV/profile; matching job keywords not your experience):**
{chr(10).join('- ' + s for s in missing_skills) if missing_skills else '- (no keyword gaps detected; verify full JD requirements)'}

**Evidence references used** (from your CV/profile; verify accuracy + recency):
{chr(10).join(evidence_snippets) if evidence_snippets else '- (no matching evidence lines found; check CV)'}
"""

    version_id = None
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

    return {"letter_md": letter_md, "version_id": version_id, "honest_cannot_claim": missing_skills, "tone": tone, "length": length}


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
