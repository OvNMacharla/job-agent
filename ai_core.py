# ai_core.py
"""
Scoring without LLM — fast keyword-based TF-IDF style matching.
Cover letter still uses Claude API (only called when score passes threshold).
"""

import re
import math
import anthropic
from collections import Counter

# ── Skill taxonomy ─────────────────────────────────────────────────────────────
SKILL_ALIASES = {
    "ml":           "machine learning",
    "ai":           "artificial intelligence",
    "nlp":          "natural language processing",
    "cv":           "computer vision",
    "dl":           "deep learning",
    "js":           "javascript",
    "ts":           "typescript",
    "py":           "python",
    "k8s":          "kubernetes",
    "tf":           "tensorflow",
    "gcp":          "google cloud",
    "aws":          "amazon web services",
    "az":           "azure",
    "pg":           "postgresql",
    "mongo":        "mongodb",
    "react.js":     "react",
    "node.js":      "nodejs",
    "vue.js":       "vue",
    "next.js":      "nextjs",
    "scikit-learn": "sklearn",
}

STOP_WORDS = {
    "the","and","for","are","with","this","that","have","from","will",
    "your","our","you","all","can","has","more","been","also","its",
    "any","one","may","not","but","such","each","they","them","their",
    "who","what","when","where","how","which","both","into","than",
    "over","after","was","were","had","did","an","a","in","of","to",
    "is","it","be","by","at","on","or","as","we","us",
}


# ── Text utils ─────────────────────────────────────────────────────────────────

def clean(text: str) -> str:
    text = text.lower()
    text = re.sub(r'[^a-z0-9\s\+\#]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    # Apply aliases
    for alias, canonical in SKILL_ALIASES.items():
        text = re.sub(r'\b' + re.escape(alias) + r'\b', canonical, text)
    return text


def tokenize(text: str) -> list:
    tokens = clean(text).split()
    # Include bigrams (e.g. "machine learning", "data engineer")
    unigrams = [t for t in tokens if t not in STOP_WORDS and len(t) > 2]
    bigrams  = [tokens[i] + ' ' + tokens[i+1]
                for i in range(len(tokens)-1)
                if tokens[i] not in STOP_WORDS and tokens[i+1] not in STOP_WORDS]
    return unigrams + bigrams


def tfidf_vector(tokens: list, idf: dict) -> dict:
    tf = Counter(tokens)
    total = sum(tf.values()) or 1
    return {t: (count / total) * idf.get(t, 1.0) for t, count in tf.items()}


def cosine(a: dict, b: dict) -> float:
    keys = set(a) & set(b)
    if not keys:
        return 0.0
    dot  = sum(a[k] * b[k] for k in keys)
    norm_a = math.sqrt(sum(v*v for v in a.values())) or 1
    norm_b = math.sqrt(sum(v*v for v in b.values())) or 1
    return dot / (norm_a * norm_b)


# ── Main scoring function ──────────────────────────────────────────────────────

def score_job_match(resume_text: str, job_description: str) -> dict:
    """
    Returns:
      match_score    float 0-1
      matching_skills list[str]
      missing_skills  list[str]
      recommendation  'apply' | 'skip'
    """
    if not resume_text or not job_description:
        return {
            "match_score": 0.0,
            "matching_skills": [],
            "missing_skills": [],
            "recommendation": "skip",
        }

    resume_tokens = tokenize(resume_text)
    jd_tokens     = tokenize(job_description)

    # Build a simple IDF from the two documents
    all_tokens = set(resume_tokens + jd_tokens)
    idf = {t: math.log(3 / (1 + sum([t in resume_tokens, t in jd_tokens]))) + 1
           for t in all_tokens}

    resume_vec = tfidf_vector(resume_tokens, idf)
    jd_vec     = tfidf_vector(jd_tokens, idf)

    score = round(cosine(resume_vec, jd_vec), 4)
    # Scale: cosine for short docs tops ~0.3-0.6; remap to 0-1
    score = min(1.0, score * 2.5)

    # Identify matching and missing skills (unigrams only for readability)
    resume_set = set(t for t in resume_tokens if ' ' not in t)
    jd_set     = set(t for t in jd_tokens    if ' ' not in t)

    # Weight JD tokens by frequency to find "important" ones
    jd_freq    = Counter(t for t in jd_tokens if ' ' not in t)
    top_jd     = [t for t, _ in jd_freq.most_common(30)]

    matching   = sorted(set(top_jd) & resume_set)[:10]
    missing    = sorted(set(top_jd) - resume_set)[:8]

    return {
        "match_score":    score,
        "matching_skills": matching,
        "missing_skills":  missing,
        "recommendation":  "apply" if score >= 0.40 else "skip",
    }


# ── Cover letter (Claude API — only called for high-score jobs) ────────────────

def generate_cover_letter(profile: dict, job: dict) -> str:
    try:
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=600,
            messages=[{
                "role": "user",
                "content": (
                    f"Write a concise 3-paragraph cover letter.\n"
                    f"Candidate: {profile.get('name')}, "
                    f"{profile.get('experience_years')} years experience.\n"
                    f"Skills: {', '.join(profile.get('skills', []))}\n"
                    f"Role: {job.get('title')} at {job.get('company')}\n"
                    f"JD snippet: {job.get('description', '')[:400]}\n"
                    f"Keep it professional, specific, under 180 words. "
                    f"No placeholders."
                )
            }]
        )
        return resp.content[0].text.strip()
    except Exception as e:
        print(f" Cover letter API error: {e}")
        name = profile.get("name", "")
        role = job.get("title", "this role")
        company = job.get("company", "your company")
        exp = profile.get("experience_years", 0)
        skills = ", ".join(profile.get("skills", [])[:5])
        return (
            f"Dear Hiring Manager,\n\n"
            f"I am {name}, a professional with {exp}+ years of experience. "
            f"I am excited to apply for the {role} position at {company}. "
            f"My expertise in {skills} aligns well with your requirements.\n\n"
            f"I look forward to discussing how I can contribute to your team.\n\n"
            f"Best regards,\n{name}"
        )