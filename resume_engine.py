# resume_engine.py
"""
ATS Scoring + Resume Generation Engine

For every job:
1. Score resume against JD using keyword matching (fast, no API)
2. If score < threshold → generate a tailored resume via Claude API
3. Save generated resume as PDF using reportlab
4. Store resume path in MongoDB linked to that job URL
5. Dashboard shows download link per job
"""

import os
import re
import json
import math
from datetime import datetime
from collections import Counter
from pathlib import Path

# ── Constants ──────────────────────────────────────────────────────────────────
RESUME_OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "generated_resumes")
os.makedirs(RESUME_OUT_DIR, exist_ok=True)

ATS_GENERATE_THRESHOLD = 0.55   # generate tailored resume if ATS score below this


# ══════════════════════════════════════════════════════════════════════════════
#  ATS SCORE  (keyword-based, no API)
# ══════════════════════════════════════════════════════════════════════════════

STOP_WORDS = {
    "the","and","for","are","with","this","that","have","from","will","your",
    "our","you","all","can","has","more","been","also","its","any","one","may",
    "not","but","such","each","they","them","their","who","what","when","where",
    "how","which","both","into","than","over","after","was","were","had","did",
    "an","a","in","of","to","is","it","be","by","at","on","or","as","we","us",
    "work","working","experience","years","year","skills","ability","knowledge",
    "strong","good","great","excellent","required","preferred","bonus","plus",
    "including","etc","well","highly","related","relevant","role","position",
    "team","company","business","using","use","used","across","within","through",
}

SKILL_ALIASES = {
    "ml":"machine learning","ai":"artificial intelligence",
    "nlp":"natural language processing","cv":"computer vision",
    "dl":"deep learning","js":"javascript","ts":"typescript",
    "py":"python","k8s":"kubernetes","tf":"tensorflow",
    "gcp":"google cloud","aws":"amazon web services","az":"azure",
    "pg":"postgresql","mongo":"mongodb","react.js":"react",
    "node.js":"nodejs","vue.js":"vue","next.js":"nextjs",
    "scikit-learn":"sklearn","pyspark":"spark",
}

SECTION_WEIGHTS = {
    "skills":      2.0,
    "experience":  1.5,
    "summary":     1.2,
    "education":   0.8,
    "other":       1.0,
}


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s\+\#\.]', ' ', text)
    for alias, canonical in SKILL_ALIASES.items():
        text = re.sub(r'\b' + re.escape(alias) + r'\b', canonical, text)
    return re.sub(r'\s+', ' ', text).strip()


def extract_tokens(text: str) -> list:
    words   = normalize(text).split()
    uni     = [w for w in words if w not in STOP_WORDS and len(w) > 2]
    bigrams = [words[i] + ' ' + words[i+1]
               for i in range(len(words)-1)
               if words[i] not in STOP_WORDS and words[i+1] not in STOP_WORDS]
    return uni + bigrams


def detect_section(line: str) -> str:
    l = line.lower()
    if any(w in l for w in ["skill","technolog","tool","stack","proficien","expertise"]):
        return "skills"
    if any(w in l for w in ["experience","employment","work history","career","position"]):
        return "experience"
    if any(w in l for w in ["summary","objective","profile","about","overview"]):
        return "summary"
    if any(w in l for w in ["education","degree","university","college","qualification"]):
        return "education"
    return None


def weighted_resume_tokens(resume_text: str) -> dict:
    """Return token → weighted_tf dict respecting section weights."""
    lines   = resume_text.split('\n')
    current = "other"
    tok_weights = Counter()

    for line in lines:
        sec = detect_section(line)
        if sec:
            current = sec
        weight = SECTION_WEIGHTS.get(current, 1.0)
        for tok in extract_tokens(line):
            tok_weights[tok] += weight

    total = sum(tok_weights.values()) or 1
    return {t: w / total for t, w in tok_weights.items()}


def ats_score(resume_text: str, job_description: str) -> dict:
    """
    Returns:
      score           float 0-100  (ATS percentage)
      matching        list[str]    keywords found in both
      missing         list[str]    important JD keywords missing from resume
      sections        dict         per-section match breakdown
      grade           str          A/B/C/D/F
    """
    if not resume_text or not job_description:
        return _empty_score()

    resume_vec = weighted_resume_tokens(resume_text)
    jd_tokens  = extract_tokens(job_description)
    jd_freq    = Counter(jd_tokens)

    # Top JD keywords by frequency (these are what ATS systems look for)
    top_jd  = [t for t, _ in jd_freq.most_common(40)]

    resume_set  = set(resume_vec.keys())
    jd_set      = set(top_jd)

    matching = sorted(jd_set & resume_set)
    missing  = sorted(jd_set - resume_set)

    # Score = weighted overlap
    match_weight = sum(resume_vec.get(t, 0) * jd_freq[t] for t in matching)
    total_weight = sum(jd_freq[t] for t in top_jd) or 1
    raw_score    = match_weight / total_weight

    # Scale to 0-100 (cosine-style scores are low; multiply and cap)
    score = min(100, round(raw_score * 180, 1))

    # Per-section breakdown
    sections = _section_breakdown(resume_text, top_jd)

    grade = "A" if score >= 80 else "B" if score >= 65 else "C" if score >= 50 else "D" if score >= 35 else "F"

    return {
        "score":    score,
        "grade":    grade,
        "matching": matching[:15],
        "missing":  missing[:12],
        "sections": sections,
        "needs_tailoring": score < ATS_GENERATE_THRESHOLD * 100,
    }


def _section_breakdown(resume_text: str, jd_keywords: list) -> dict:
    lines    = resume_text.split('\n')
    current  = "other"
    sections = {"skills": [], "experience": [], "summary": [], "education": [], "other": []}
    jd_set   = set(jd_keywords)

    for line in lines:
        sec = detect_section(line)
        if sec:
            current = sec
        toks = set(extract_tokens(line))
        hits = toks & jd_set
        if hits:
            sections[current].extend(hits)

    return {s: len(set(hits)) for s, hits in sections.items()}


def _empty_score():
    return {"score": 0, "grade": "F", "matching": [], "missing": [],
            "sections": {}, "needs_tailoring": True}


# ══════════════════════════════════════════════════════════════════════════════
#  RESUME GENERATION  (Claude API)
# ══════════════════════════════════════════════════════════════════════════════

def generate_tailored_resume(profile: dict, job: dict,
                              original_resume: str, missing_keywords: list) -> dict:
    """
    Generate a tailored resume for the job using Claude.
    Returns { text: str, pdf_path: str, filename: str }
    """
    try:
        import anthropic
        client = anthropic.Anthropic()

        company  = job.get("company", "")
        title    = job.get("title", "")
        jd_snip  = job.get("description", "")[:800]
        missing  = ", ".join(missing_keywords[:12])

        prompt = f"""You are an expert resume writer and ATS optimization specialist.

Task: Rewrite the candidate's resume to be highly tailored for this specific job.

JOB: {title} at {company}
JD SNIPPET: {jd_snip}
MISSING KEYWORDS TO INCORPORATE: {missing}

ORIGINAL RESUME:
{original_resume}

RULES:
1. Keep all facts 100% truthful — only rephrase and reorder, never invent experience
2. Naturally incorporate the missing keywords where they genuinely apply
3. Lead with a targeted summary mentioning the role and company type
4. Reorder bullet points so most relevant achievements appear first
5. Use action verbs and quantified results
6. Keep to 1 page if < 5 years experience, 2 pages max otherwise
7. Output ONLY the resume text, no commentary

FORMAT (plain text, use | as section divider):
NAME | EMAIL | PHONE | LOCATION | LINKEDIN

PROFESSIONAL SUMMARY
[2-3 sentences targeted to this role]

SKILLS
[Comma-separated, ATS-optimized]

EXPERIENCE
[Company | Title | Dates]
• [Achievement with metric]
• [Achievement with metric]

EDUCATION
[Degree | Institution | Year]
"""

        resp = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}]
        )
        resume_text = resp.content[0].text.strip()

        # Save to PDF
        pdf_path, filename = _save_resume_pdf(resume_text, profile, title, company)

        return {
            "text":     resume_text,
            "pdf_path": pdf_path,
            "filename": filename,
            "status":   "generated",
        }

    except Exception as e:
        print(f"  Resume generation error: {e}")
        return {"text": "", "pdf_path": "", "filename": "", "status": "failed"}


def _save_resume_pdf(resume_text: str, profile: dict,
                     job_title: str, company: str) -> tuple:
    """Save resume text as a formatted PDF. Returns (path, filename)."""

    # Sanitise filename
    safe_company = re.sub(r'[^a-zA-Z0-9]', '_', company)[:20]
    safe_title   = re.sub(r'[^a-zA-Z0-9]', '_', job_title)[:20]
    timestamp    = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename     = f"resume_{safe_title}_{safe_company}_{timestamp}.pdf"
    pdf_path     = os.path.join(RESUME_OUT_DIR, filename)

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
        from reportlab.lib.enums import TA_LEFT, TA_CENTER

        doc = SimpleDocTemplate(
            pdf_path, pagesize=A4,
            leftMargin=18*mm, rightMargin=18*mm,
            topMargin=14*mm, bottomMargin=14*mm
        )

        DARK   = colors.HexColor('#1a1a2e')
        ACCENT = colors.HexColor('#4f8eff')
        GRAY   = colors.HexColor('#555555')

        styles = getSampleStyleSheet()

        s_name = ParagraphStyle('name', fontSize=20, fontName='Helvetica-Bold',
                                textColor=DARK, spaceAfter=2, alignment=TA_CENTER)
        s_contact = ParagraphStyle('contact', fontSize=9, fontName='Helvetica',
                                   textColor=GRAY, spaceAfter=8, alignment=TA_CENTER)
        s_section = ParagraphStyle('section', fontSize=11, fontName='Helvetica-Bold',
                                   textColor=ACCENT, spaceBefore=10, spaceAfter=3)
        s_body = ParagraphStyle('body', fontSize=9.5, fontName='Helvetica',
                                textColor=DARK, spaceAfter=3, leading=14)
        s_bullet = ParagraphStyle('bullet', fontSize=9.5, fontName='Helvetica',
                                  textColor=DARK, spaceAfter=2, leading=13,
                                  leftIndent=12, bulletIndent=0)

        story  = []
        lines  = resume_text.split('\n')
        in_section = False

        for i, line in enumerate(lines):
            line = line.strip()
            if not line:
                story.append(Spacer(1, 3))
                continue

            # First line = name
            if i == 0:
                parts = line.split('|')
                story.append(Paragraph(parts[0].strip(), s_name))
                if len(parts) > 1:
                    contact = ' · '.join(p.strip() for p in parts[1:] if p.strip())
                    story.append(Paragraph(contact, s_contact))
                story.append(HRFlowable(width="100%", thickness=1.5,
                                        color=ACCENT, spaceAfter=6))
                continue

            # Section headers (all caps or known headers)
            is_header = (line.isupper() and len(line) > 3) or any(
                line.upper().startswith(h) for h in
                ["PROFESSIONAL","SUMMARY","SKILLS","EXPERIENCE",
                 "EDUCATION","CERTIF","PROJECT","AWARD"]
            )
            if is_header:
                story.append(Paragraph(line.title(), s_section))
                story.append(HRFlowable(width="100%", thickness=0.5,
                                        color=colors.lightgrey, spaceAfter=4))
                in_section = True
                continue

            # Bullet points
            if line.startswith(('•', '-', '*', '·')):
                clean = line.lstrip('•-*· ').strip()
                story.append(Paragraph(f"• {clean}", s_bullet))
                continue

            # Company | Title | Dates line
            if '|' in line and in_section:
                parts = [p.strip() for p in line.split('|')]
                bold_part = f"<b>{parts[0]}</b>"
                rest      = ' | '.join(parts[1:])
                story.append(Paragraph(f"{bold_part}  {rest}", s_body))
                continue

            # Regular body text
            story.append(Paragraph(line, s_body))

        doc.build(story)
        print(f" Resume PDF saved: {filename}")
        return pdf_path, filename

    except ImportError:
        # Fallback: save as plain text file
        txt_path = pdf_path.replace('.pdf', '.txt')
        with open(txt_path, 'w', encoding='utf-8') as f:
            f.write(resume_text)
        filename = filename.replace('.pdf', '.txt')
        print(f" Resume saved as text (install reportlab for PDF): {filename}")
        return txt_path, filename

    except Exception as e:
        print(f"  PDF error: {e}")
        return "", ""


# ══════════════════════════════════════════════════════════════════════════════
#  SERVE GENERATED RESUME  (called by server)
# ══════════════════════════════════════════════════════════════════════════════

def list_generated_resumes() -> list:
    """List all generated resume files with metadata."""
    files = []
    for f in sorted(Path(RESUME_OUT_DIR).iterdir(), reverse=True):
        if f.suffix in ('.pdf', '.txt'):
            files.append({
                "filename":   f.name,
                "path":       str(f),
                "size":       f.stat().st_size,
                "created_at": datetime.fromtimestamp(f.stat().st_ctime).isoformat(),
            })
    return files


def get_resume_path(filename: str) -> str:
    path = os.path.join(RESUME_OUT_DIR, filename)
    return path if os.path.exists(path) else ""