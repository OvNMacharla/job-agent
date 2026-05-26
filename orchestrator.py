# orchestrator.py
import os, asyncio
from datetime import datetime
from dotenv import load_dotenv
import db
from ai_core import score_job_match, generate_cover_letter
from resume_engine import ats_score, generate_tailored_resume, ATS_GENERATE_THRESHOLD

load_dotenv()

from adapters.linkedin import LinkedInAdapter
from adapters.naukri   import NaukriAdapter
from adapters.hirist   import HiristAdapter

ADAPTERS = {"linkedin": LinkedInAdapter, "naukri": NaukriAdapter, "hirist": HiristAdapter}


# ── Helpers ────────────────────────────────────────────────────────────────────

def log_application(job: dict, status: str, score: float,
                    ats: dict = None, cover_letter: str = "",
                    generated_resume: dict = None):
    record = {
        "timestamp":    datetime.utcnow().isoformat(),
        "title":        job.get("title", ""),
        "company":      job.get("company", ""),
        "location":     job.get("location", ""),
        "url":          job.get("url", ""),
        "source":       job.get("source", ""),
        "match_score":  round(score, 4),
        "status":       status,
        "cover_letter": cover_letter,
        # ATS fields
        "ats_score":    ats.get("score", 0)    if ats else 0,
        "ats_grade":    ats.get("grade", "—")  if ats else "—",
        "ats_missing":  ats.get("missing", []) if ats else [],
        "ats_matching": ats.get("matching", [])if ats else [],
        # Generated resume
        "resume_filename": generated_resume.get("filename", "") if generated_resume else "",
        "resume_path":     generated_resume.get("pdf_path", "") if generated_resume else "",
        "resume_status":   generated_resume.get("status", "")   if generated_resume else "",
    }
    db.upsert_application(record)
    return record


def deduplicate(jobs: list, seen_urls: set) -> list:
    key_seen = set()
    fresh    = []
    for job in jobs:
        url = job.get("url", "")
        key = (job.get("title","").lower().strip(), job.get("company","").lower().strip())
        if url in seen_urls or key in key_seen:
            continue
        key_seen.add(key)
        seen_urls.add(url)
        fresh.append(job)
    return fresh


def print_summary(records: list):
    if not records:
        print("\n No jobs processed.")
        return
    by = {}
    for r in records:
        by.setdefault(r["status"], []).append(r)
    icons = {"applied":"Applied","redirected":"Redirected","preview":"Preview",
             "skipped":"Skipped","failed":"Failed","low_score":"LowScore"}
    print("\n" + "="*58)
    print(" SESSION SUMMARY")
    for s, items in by.items():
        print(f"  {icons.get(s,'•')}  {s:<15}: {len(items)}")

    print(f"  Total: {len(records)}")

    # Show generated resumes
    gen = [r for r in records if r.get("resume_filename")]
    if gen:
        print(f"\n  Tailored Resumes Generated ({len(gen)}):")
        for r in gen:
            grade = r.get("ats_grade","?")
            score = r.get("ats_score",0)
            print(f"    • {r['title']} @ {r['company']}  ATS:{score:.0f}% [{grade}]")
            print(f"      ↳ {r['resume_filename']}")



# ── Main agent ─────────────────────────────────────────────────────────────────

async def run_agent(user_profile, platform_config):
    from playwright.async_api import async_playwright

    pages_per_search = getattr(platform_config, "pages_per_search", 1)


    print(" JOBFLOW AGENT")

    print(f"  Platforms     : {', '.join(platform_config.enabled_platforms)}")
    print(f"  Roles         : {', '.join(user_profile.preferred_roles)}")
    print(f"  Locations     : {', '.join(user_profile.preferred_locations)}")
    print(f"  Pages/search  : {pages_per_search}")
    print(f"  Auto-apply    : {platform_config.auto_apply}")
    print(f"  Min score     : {platform_config.min_match_score:.0%}")
    print(f"  ATS generate  : below {ATS_GENERATE_THRESHOLD*100:.0f}%")
    print(f"  Daily limit   : {platform_config.max_applications_per_day}")


    seen_urls = db.load_seen_urls()
    seen_urls.update(db.get_applied_urls())

    session_records  = []
    applied_count    = 0
    redirected_count = 0

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page    = await browser.new_page()
        await page.set_extra_http_headers({"User-Agent":
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"})

        # ── Login ──────────────────────────────────────────────────────────
        active = {}
        for pname in platform_config.enabled_platforms:
            cls = ADAPTERS.get(pname)
            if not cls:
                continue
            email    = os.getenv(f"{pname.upper()}_EMAIL", "")
            password = os.getenv(f"{pname.upper()}_PASSWORD", "")
            if not email or not password:
                print(f" No credentials for {pname}")
                continue
            try:
                adapter = cls(email=email, password=password)
                await adapter.login(page)
                active[pname] = adapter
                await asyncio.sleep(2)
            except Exception as e:
                print(f" {pname} login: {e}")

        if not active:
            print(" No platforms logged in — exiting")
            await browser.close()
            return

        # ── Search ─────────────────────────────────────────────────────────
        print("\n Searching...\n")
        all_jobs = []
        for pname, adapter in active.items():
            for role in user_profile.preferred_roles:
                for loc in user_profile.preferred_locations:
                    try:
                        if pname == "naukri":
                            jobs = await adapter.search_jobs(
                                page, role, loc, max_scrolls=pages_per_search)
                        else:
                            jobs = await adapter.search_jobs(page, role, loc)
                        for job in jobs:
                            job["_platform"] = pname
                        all_jobs.extend(jobs)
                        await asyncio.sleep(2)
                    except Exception as e:
                        print(f"   [{pname}/{role}/{loc}]: {e}")

        print(f"\n Raw collected : {len(all_jobs)}")
        fresh = deduplicate(all_jobs, seen_urls)
        print(f" New (unseen)  : {len(fresh)}")

        # Save seen URLs immediately
        db.add_seen_urls([j.get("url","") for j in all_jobs if j.get("url")])

        if not fresh:
            print("\n  No new jobs. Click 'Clear Seen Jobs' in dashboard to reset.\n")
            await browser.close()
            return


        # ── Process each job ───────────────────────────────────────────────
        for i, job in enumerate(fresh, 1):
            if applied_count + redirected_count >= platform_config.max_applications_per_day:
                print(f"\n Daily limit ({platform_config.max_applications_per_day}) reached")
                break

            pname   = job.get("_platform", "")
            adapter = active.get(pname)
            if not adapter:
                continue

            print(f"\n[{i}/{len(fresh)}] {job['title']} at {job['company']} | {pname.upper()}")

            # ── Fetch description ───────────────────────────────────────────
            desc = ""
            try:
                if hasattr(adapter, "get_job_description"):
                    desc = await adapter.get_job_description(page, job["url"])
                    await asyncio.sleep(1)
            except Exception as e:
                print(f" ️  Description: {e}")
            job["description"] = desc

            # ── ATS Score ───────────────────────────────────────────────────
            ats = ats_score(user_profile.resume_text, desc or job["title"])
            grade_icon = {"A":"A","B":"B","C":"C","D":"D","F":"F"}.get(ats["grade"],"⬜")
            print(f"  {grade_icon} ATS: {ats['score']:.0f}% [{ats['grade']}]"
                  f"   {', '.join(ats['matching'][:4]) or '—'}"
                  f"   {', '.join(ats['missing'][:3]) or '—'}")

            # ── Semantic score (for filter threshold) ───────────────────────
            sem = score_job_match(user_profile.resume_text, desc or job["title"])
            match_score = sem["match_score"]

            if match_score < platform_config.min_match_score:
                print(f"   Match {match_score:.0%} below threshold — skip")
                session_records.append(
                    log_application(job, "low_score", match_score, ats))
                continue

            # ── Generate tailored resume if ATS score is low ────────────────
            generated_resume = None
            if ats["needs_tailoring"] and user_profile.resume_text:
                print(f" ATS score low ({ats['score']:.0f}%) — generating tailored resume...")
                generated_resume = generate_tailored_resume(
                    profile      = user_profile.dict(),
                    job          = job,
                    original_resume = user_profile.resume_text,
                    missing_keywords = ats["missing"],
                )
                if generated_resume.get("status") == "generated":
                    print(f"  Tailored resume: {generated_resume['filename']}")
                    # Use tailored resume text for this application's scoring
                    tailored_ats = ats_score(generated_resume["text"], desc or job["title"])
                    print(f"  After tailoring: {tailored_ats['score']:.0f}% [{tailored_ats['grade']}]")
            else:
                print(f" ATS score OK — using original resume")

            # ── Generate cover letter ───────────────────────────────────────
            cover = ""
            try:
                cover = generate_cover_letter(user_profile.dict(), job)
            except Exception as e:
                print(f"  Cover letter: {e}")

            # ── Preview mode ────────────────────────────────────────────────
            if not platform_config.auto_apply:
                print(f"  PREVIEW — {job['url']}")
                session_records.append(
                    log_application(job, "preview", match_score, ats, cover, generated_resume))
                continue

            # ── Apply ───────────────────────────────────────────────────────
            print(f"  Applying...")

            # If we generated a tailored resume, use it for upload
            apply_profile = user_profile.dict()
            if generated_resume and generated_resume.get("pdf_path"):
                apply_profile["resume_path"] = generated_resume["pdf_path"]

            try:
                result = await adapter.apply(
                    page=page, job_url=job["url"],
                    profile=apply_profile, cover_letter=cover)
            except Exception as e:
                print(f"  {e}")
                result = "failed"

            icons = {"applied":"","redirected":"","skipped":"","failed":""}
            print(f"  {icons.get(result,'•')} {result.upper()}")

            # If failed or redirected, user can apply manually
            # — tailored resume download link is stored in DB for them
            if result in ("failed", "redirected") and generated_resume:
                print(f"   Apply manually with tailored resume: {generated_resume['filename']}")

            session_records.append(
                log_application(job, result, match_score, ats,
                                cover if result == "applied" else "",
                                generated_resume))

            if result == "applied":
                applied_count += 1
            elif result == "redirected":
                redirected_count += 1
            await asyncio.sleep(3)

        await browser.close()
        print_summary(session_records)
        print(f" All data saved to MongoDB")
        if any(r.get("resume_filename") for r in session_records):
            print(f" Tailored resumes: {os.path.abspath('generated_resumes/')}\n")