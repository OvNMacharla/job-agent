# main.py
import os, asyncio
from dotenv import load_dotenv
from extract_resume import extract_resume
import db
from config import UserProfile, PlatformConfig
from orchestrator import run_agent

load_dotenv()

def build_profile_from_config(cfg: dict):
    resume_path = cfg.get("resume_path", "")

    # Auto-detect resume format and extract text
    ext = os.path.splitext(resume_path)[1].lower() if resume_path else ""
    resume_text = ""
    if resume_path and os.path.exists(resume_path):
        try:
            if ext == ".txt":
                resume_text = extract_resume(txt_path=resume_path)
            elif ext == ".pdf":
                print(resume_path)
                resume_text = extract_resume(pdf_path=resume_path)
            elif ext in (".doc", ".docx"):
                resume_text = extract_resume(docx_path=resume_path)
            #if resume_text:
                # print(f"  Resume loaded: {os.path.basename(resume_path)} ({len(resume_text)} chars)")
        except Exception as e:
            print(f" Could not read resume: {e}")
    else:
        print(f" ️  Resume not found at: {resume_path}")

    profile = UserProfile(
        name                = cfg.get("candidate_name", ""),
        email               = cfg.get("naukri_email") or cfg.get("linkedin_email", ""),
        phone               = cfg.get("phone", ""),
        resume_path         = resume_path,
        resume_text         = resume_text,
        skills              = cfg.get("skills", []),
        experience_years    = int(cfg.get("experience_years", 0) or 0),
        preferred_roles     = cfg.get("preferred_roles", []),
        preferred_locations = cfg.get("preferred_locations", []),
        current_salary      = str(cfg.get("current_salary", "") or ""),
        expected_salary     = str(cfg.get("expected_salary", "") or ""),
        notice_period       = str(cfg.get("notice_period", "30") or "30"),
        linkedin_url        = cfg.get("linkedin_url", ""),
        summary             = cfg.get("summary", ""),
    )
    return profile


def build_platform_config(cfg: dict):
    return PlatformConfig(
        enabled_platforms        = cfg.get("enabled_platforms", []),
        auto_apply               = cfg.get("auto_apply", False),
        max_applications_per_day = int(cfg.get("max_applications", 20) or 20),
        min_match_score          = float(cfg.get("min_match_score", 0.40) or 0.40),
        pages_per_search         = int(cfg.get("pages_per_search", 1) or 1),
    )


def validate_config(cfg: dict) -> list:
    """Return list of error messages. Empty list = all good."""
    errors = []

    if not cfg:
        errors.append("No config found in database — fill details in dashboard first")
        return errors

    if not cfg.get("enabled_platforms"):
        errors.append("No platforms selected (Naukri / LinkedIn / Hirist)")

    platforms = cfg.get("enabled_platforms", [])
    if "naukri" in platforms:
        if not cfg.get("naukri_email"):
            errors.append("Naukri email is missing")
        if not cfg.get("naukri_password"):
            errors.append("Naukri password is missing")
    if "linkedin" in platforms:
        if not cfg.get("linkedin_email"):
            errors.append("LinkedIn email is missing")
        if not cfg.get("linkedin_password"):
            errors.append("LinkedIn password is missing")
    if "hirist" in platforms:
        if not cfg.get("hirist_email"):
            errors.append("Hirist email is missing")
        if not cfg.get("hirist_password"):
            errors.append("Hirist password is missing")

    if not cfg.get("anthropic_api_key"):
        errors.append("Anthropic API key is missing")

    rp = cfg.get("resume_path", "")
    if not rp:
        errors.append("Resume not uploaded")
    elif not os.path.exists(rp):
        errors.append(f"Resume file not found at: {rp}")

    if not cfg.get("preferred_roles"):
        errors.append("No preferred roles set (e.g. data engineer, ml engineer)")

    if not cfg.get("preferred_locations"):
        errors.append("No preferred locations set (e.g. bangalore, remote)")

    if not cfg.get("candidate_name"):
        errors.append("Candidate name is missing")

    return errors


def print_config_summary(cfg: dict):
    print("  CONFIG LOADED FROM MONGODB")
    print(f"  Name       : {cfg.get('candidate_name','—')}")
    print(f"  Platforms  : {', '.join(cfg.get('enabled_platforms',[]) or ['—'])}")
    print(f"  Roles      : {', '.join(cfg.get('preferred_roles',[]) or ['—'])}")
    print(f"  Locations  : {', '.join(cfg.get('preferred_locations',[]) or ['—'])}")
    print(f"  Pages/srch : {cfg.get('pages_per_search', 1)}")
    print(f"  Auto-apply : {cfg.get('auto_apply', False)}")
    print(f"  Min score  : {float(cfg.get('min_match_score', 0.40)):.0%}")
    print(f"  Daily limit: {cfg.get('max_applications', 20)}")
    rp = cfg.get('resume_path','')
    print(f"  Resume     : {os.path.basename(rp) if rp else '—'}")


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    print("\n  JobFlow Agent starting up...")

    # Step 1: Connect to MongoDB
    if not db.is_connected():
        print("\n  Cannot connect to MongoDB.")
        print("    Check your MONGO_URI in .env or ensure MongoDB is running.")
        print("    Default: mongodb://localhost:27017/jobflow\n")
        return

    # Step 2: Load config
    cfg = db.load_config()

    # Step 3: Validate — print all errors and exit if any
    errors = validate_config(cfg)
    if errors:
        print("\n Cannot start — please fix the following in the dashboard:\n")
        for i, err in enumerate(errors, 1):
            print(f"    {i}. {err}")
        print(f"\n    Open http://localhost:8765 Start Agent tab\n")
        return

    # Step 4: Show what we loaded
    print_config_summary(cfg)

    # Step 5: Build profile and config objects
    profile         = build_profile_from_config(cfg)
    platform_config = build_platform_config(cfg)

    if not profile.resume_text:
        print(" Resume text is empty — cannot score jobs. Check your resume file.\n")
        return

    # Step 6: Run
    asyncio.run(run_agent(profile, platform_config))


if __name__ == "__main__":
    main()