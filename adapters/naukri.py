# adapters/naukri.py
import asyncio, os, re
from playwright.async_api import Page


class NaukriAdapter:
    def __init__(self, email: str, password: str):
        self.email        = email
        self.password     = password
        self.platform     = "naukri"
        self.applied_urls = set()

    # ══════════════════════════════════════════════════════════════════════
    #  LOGIN
    # ══════════════════════════════════════════════════════════════════════

    async def login(self, page: Page):
        print(" Logging into Naukri...")
        await page.goto("https://www.naukri.com/nlogin/login")
        await page.wait_for_timeout(2000)
        try:
            await page.fill("#usernameField", self.email)
            await page.fill("#passwordField", self.password)
            await page.click("button[type='submit']")
            await page.wait_for_timeout(3000)
            if "login" not in page.url:
                print(" Naukri login successful")
            else:
                print(" Still on login — solve CAPTCHA manually (15s)")
                await page.wait_for_timeout(15000)
        except Exception as e:
            print(f" Login error: {e}")

    # ══════════════════════════════════════════════════════════════════════
    #  SEARCH  — now accepts max_pages parameter
    # ══════════════════════════════════════════════════════════════════════

    async def search_jobs(
            self,
            page: Page,
            role,
            location,
            experience: int = 2,
            job_age: int = 1,
            max_scrolls: int = 20
    ) -> list:

        from urllib.parse import quote

        # =====================================================
        # SUPPORT MULTIPLE INPUTS
        # =====================================================

        roles = role if isinstance(role, list) else [role]

        locations = (
            location
            if isinstance(location, list)
            else [location]
        )

        all_jobs = []
        seen_urls = set()

        # =====================================================
        # LOOP ROLES
        # =====================================================

        for current_role in roles:

            for current_location in locations:

                try:

                    print(
                        f"\nSearching Latest Jobs"
                        f"\nRole      : {current_role}"
                        f"\nLocation  : {current_location}"
                    )

                    # =============================================
                    # URL BUILD
                    # =============================================

                    slug_role = (
                        str(current_role)
                        .strip()
                        .lower()
                        .replace(" ", "-")
                    )

                    slug_loc = (
                        str(current_location)
                        .strip()
                        .lower()
                        .replace(" ", "-")
                    )

                    encoded_role = quote(
                        str(current_role).strip()
                    )

                    encoded_loc = quote(
                        str(current_location).strip()
                    )

                    url = (
                        f"https://www.naukri.com/"
                        f"{slug_role}-jobs-in-{slug_loc}"
                        f"?k={encoded_role}"
                        f"&loc={encoded_loc}"
                        f"&experience={experience}"
                        f"&jobAge={job_age}"
                        f"&sortBy=DD"
                    )

                    print(f"\nOpening URL:\n{url}")

                    # =============================================
                    # OPEN PAGE
                    # =============================================

                    await page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=60000
                    )

                    await page.wait_for_timeout(5000)

                    # =============================================
                    # MASSIVE SCROLL
                    # =============================================

                    previous_count = 0

                    for scroll_no in range(max_scrolls):

                        print(
                            f"\nScrolling {scroll_no + 1}"
                        )

                        await page.mouse.wheel(
                            0,
                            8000
                        )

                        await page.wait_for_timeout(
                            2500
                        )

                        cards = await page.query_selector_all(
                            "article.jobTuple, "
                            "div.jobTuple, "
                            ".cust-job-tuple, "
                            "div[class*='srp-jobtuple']"
                        )

                        current_count = len(cards)

                        print(
                            f"Cards Loaded: {current_count}"
                        )

                        # stop if no new jobs loaded
                        if current_count == previous_count:
                            print(
                                "\nNo more new jobs loading"
                            )

                            break

                        previous_count = current_count

                    # =============================================
                    # FINAL CARD FETCH
                    # =============================================

                    cards = await page.query_selector_all(
                        "article.jobTuple, "
                        "div.jobTuple, "
                        ".cust-job-tuple, "
                        "div[class*='srp-jobtuple']"
                    )

                    print(
                        f"\nTotal Cards Found:"
                        f" {len(cards)}"
                    )

                    # =============================================
                    # PROCESS JOBS
                    # =============================================

                    for card in cards:

                        try:

                            # =====================================
                            # TITLE + URL
                            # =====================================

                            link_el = (
                                await card.query_selector(
                                    "a.title, "
                                    "a[class*='title'], "
                                    "h2 a"
                                )
                            )

                            if not link_el:
                                continue

                            title = (
                                    await link_el.get_attribute(
                                        "title"
                                    )
                                    or await link_el.inner_text()
                            )

                            title = title.strip()

                            job_url = (
                                await link_el.get_attribute(
                                    "href"
                                )
                            )

                            if (
                                    not job_url
                                    or job_url in seen_urls
                            ):
                                continue

                            # =====================================
                            # COMPANY
                            # =====================================

                            company_el = (
                                await card.query_selector(
                                    ".comp-name, "
                                    "a.comp-name"
                                )
                            )

                            company = (
                                (
                                    await company_el.inner_text()
                                ).strip()
                                if company_el
                                else "N/A"
                            )

                            # =====================================
                            # LOCATION
                            # =====================================

                            loc_el = (
                                await card.query_selector(
                                    ".locWdth, "
                                    "li.location"
                                )
                            )

                            loc = (
                                (
                                    await loc_el.inner_text()
                                ).strip()
                                if loc_el
                                else "N/A"
                            )

                            # =====================================
                            # EXPERIENCE
                            # =====================================

                            exp_el = (
                                await card.query_selector(
                                    ".expwdth, "
                                    "li.experience"
                                )
                            )

                            exp = (
                                (
                                    await exp_el.inner_text()
                                ).strip()
                                if exp_el
                                else "N/A"
                            )

                            # =====================================
                            # SALARY
                            # =====================================

                            sal_el = (
                                await card.query_selector(
                                    ".salary, "
                                    "li.salary"
                                )
                            )

                            salary = (
                                (
                                    await sal_el.inner_text()
                                ).strip()
                                if sal_el
                                else "Not disclosed"
                            )

                            # =====================================
                            # POSTED DATE
                            # =====================================

                            posted_el = (
                                await card.query_selector(
                                    ".job-post-day, "
                                    ".days-ago"
                                )
                            )

                            posted = (
                                (
                                    await posted_el.inner_text()
                                ).strip().lower()
                                if posted_el
                                else ""
                            )

                            # =====================================
                            # STRICT LATEST FILTER
                            # =====================================

                            old_keywords = [
                                "2 days",
                                "3 days",
                                "4 days",
                                "5 days",
                                "6 days",
                                "7 days",
                                "week",
                                "month"
                            ]

                            if any(
                                    old in posted
                                    for old in old_keywords
                            ):
                                continue

                            latest_keywords = [
                                "today",
                                "just now",
                                "few hours",
                                "hour",
                                "1 day",
                                "24 hours"
                            ]

                            if not any(
                                    latest in posted
                                    for latest in latest_keywords
                            ):
                                continue

                            # =====================================
                            # SKILLS
                            # =====================================

                            skills = []

                            skill_elements = (
                                await card.query_selector_all(
                                    ".tags-gt li"
                                )
                            )

                            for skill in skill_elements:

                                try:

                                    txt = (
                                        await skill.inner_text()
                                    ).strip()

                                    if txt:
                                        skills.append(txt)

                                except:
                                    pass

                            # =====================================
                            # SAVE
                            # =====================================

                            seen_urls.add(job_url)

                            job_data = {

                                "title": title,
                                "company": company,
                                "location": loc,
                                "experience": exp,
                                "salary": salary,
                                "posted": posted,
                                "skills": skills,
                                "url": job_url,
                                "source": "naukri"
                            }

                            all_jobs.append(job_data)

                            print(
                                f"\nAdded:"
                                f"\n{title}"
                                f"\n{company}"
                                f"\n{posted}"
                            )

                        except Exception as e:

                            print(
                                f"Card Error: {e}"
                            )

                except Exception as e:

                    print(
                        f"\nSearch Error "
                        f"[{current_role}/"
                        f"{current_location}]: {e}"
                    )

        print(
            f"\n================================"
        )

        print(
            f"TOTAL LATEST JOBS: "
            f"{len(all_jobs)}"
        )

        print(
            f"================================\n"
        )

        return all_jobs
    # ══════════════════════════════════════════════════════════════════════
    #  JOB DESCRIPTION
    # ══════════════════════════════════════════════════════════════════════

    async def get_job_description(self, page: Page, job_url: str) -> str:
        try:
            await page.goto(job_url)
            await page.wait_for_timeout(2500)
            for sel in [".job-desc", ".jobDescriptionText", ".dang-inner-html",
                        "[class*='jobDesc']", "section.job-desc", ".description"]:
                el = await page.query_selector(sel)
                if el:
                    return (await el.inner_text()).strip()
        except Exception as e:
            print(f"   Description: {e}")
        return ""

    # ══════════════════════════════════════════════════════════════════════
    #  APPLY
    # ══════════════════════════════════════════════════════════════════════

    async def apply(self, page: Page, job_url: str,
                    profile: dict, cover_letter: str = "") -> str:
        if job_url in self.applied_urls:
            return "skipped"

        print(f"  {job_url[:70]}...")
        try:
            await page.goto(job_url)
            await page.wait_for_timeout(3000)

            # Body-text check for already-applied
            try:
                body = (await page.inner_text("body")).lower()
                if any(p in body for p in [
                    "you have already applied", "already applied to this job",
                    "application already submitted", "you've applied",
                ]):
                    self.applied_urls.add(job_url)
                    return "skipped"
            except:
                pass

            btn_type, btn_el = await self._detect_button(page)
            print(f"  [{btn_type}]")

            if btn_type == "already_applied":
                self.applied_urls.add(job_url)
                return "skipped"
            if btn_type == "none":
                return "skipped"
            if btn_type == "apply_on_site":
                return await self._handle_apply_on_site(
                    page, btn_el, profile, cover_letter, job_url)
            if btn_type == "apply_now":
                await btn_el.click()
                await page.wait_for_timeout(2500)
                ok = await self._handle_naukri_form(page, profile, cover_letter)
                if ok:
                    self.applied_urls.add(job_url)
                    return "applied"
                return "failed"

        except Exception as e:
            print(f"  Apply: {e}")
        return "failed"

    # ── Button detection ───────────────────────────────────────────────────────

    async def _detect_button(self, page: Page):
        checks = [
            ("already_applied", [
                "button:has-text('Applied')",
                "button:has-text('Already Applied')",
                "span.applied-text",
                "[class*='already-applied']",
            ]),
            ("apply_on_site", [
                "a:has-text('Apply on company site')",
                "button:has-text('Apply on company site')",
                "a:has-text('Apply on employer site')",
                "a:has-text('Visit company site')",
            ]),
            ("apply_now", [
                "button#apply-button",
                "button:has-text('Apply Now')",
                "button:has-text('Apply')",
                "[class*='applyBtn']",
                "button.apply-button",
            ]),
        ]
        for btype, selectors in checks:
            for sel in selectors:
                try:
                    el = await page.query_selector(sel)
                    if el and await el.is_visible():
                        return btype, el
                except:
                    continue
        return "none", None

    # ── Apply on company site ──────────────────────────────────────────────────

    async def _handle_apply_on_site(self, page, btn_el, profile,
                                    cover_letter, naukri_url):
        try:
            ext_url = await btn_el.get_attribute("href") or ""
            if ext_url and ext_url.startswith("http"):
                await page.goto(ext_url)
            else:
                await btn_el.click()
            await page.wait_for_timeout(4000)
            ok = await self._handle_external_form(page, profile, cover_letter)
            self.applied_urls.add(naukri_url)
            return "applied" if ok else "redirected"
        except Exception as e:
            print(f"  External site: {e}")
            return "redirected"

    # ── Naukri native form ─────────────────────────────────────────────────────

    async def _handle_naukri_form(self, page, profile, cover_letter) -> bool:
        await page.wait_for_timeout(1500)
        for step in range(8):
            print(f"   Step {step+1}...")
            await self._fill_all_fields(page, profile, cover_letter)
            await self._answer_screening(page, profile)
            await page.wait_for_timeout(800)
            if await self._is_success(page):
                print(" Submitted!")
                return True
            submit = await self._find_btn(page, [
                "button:has-text('Submit')", "button:has-text('Apply Now')",
                "button[type='submit']"])
            done = await self._find_btn(page, [
                "button:has-text('Done')", "button:has-text('Finish')"])
            nxt = await self._find_btn(page, [
                "button:has-text('Next')", "button:has-text('Continue')",
                "button:has-text('Save & Next')"])
            if submit:
                await submit.click()
                await page.wait_for_timeout(2500)
                print("  Submitted!")
                return True
            elif done:
                await done.click()
                return True
            elif nxt:
                await nxt.click()
                await page.wait_for_timeout(1500)
            else:
                break
        return False

    # ── External form ──────────────────────────────────────────────────────────

    async def _handle_external_form(self, page, profile, cover_letter) -> bool:
        for step in range(15):
            print(f"   External step {step+1}")
            await self._fill_all_fields(page, profile, cover_letter)
            await self._answer_screening(page, profile)
            await self._upload_resume(page, profile)
            await page.wait_for_timeout(1000)
            if await self._check_success_text(page):
                return True
            clicked = await self._advance_form(page)
            if not clicked:
                break
        return False

    # ── Fill all visible fields ────────────────────────────────────────────────

    async def _fill_all_fields(self, page, profile, cover_letter):
        try:
            inputs = await page.query_selector_all(
                "input:not([type='hidden']):not([type='file'])"
                ":not([type='checkbox']):not([type='radio'])"
                ":not([type='submit'])")
            for inp in inputs:
                try:
                    if not await inp.is_visible():
                        continue
                    if (await inp.get_attribute("value") or "").strip():
                        continue
                    itype = (await inp.get_attribute("type") or "text").lower()
                    name  = (await inp.get_attribute("name") or "").lower()
                    iid   = (await inp.get_attribute("id") or "").lower()
                    ph    = (await inp.get_attribute("placeholder") or "").lower()
                    label = await self._get_label(page, await inp.get_attribute("id") or "")
                    ctx   = " ".join([name, iid, ph, label])
                    val   = self._map_value(ctx, itype, profile, cover_letter)
                    if val:
                        await inp.fill(str(val))
                except:
                    pass

            # Textareas
            for ta in await page.query_selector_all("textarea"):
                try:
                    if not await ta.is_visible():
                        continue
                    if (await ta.input_value()).strip():
                        continue
                    name = (await ta.get_attribute("name") or "").lower()
                    ph   = (await ta.get_attribute("placeholder") or "").lower()
                    ctx  = name + " " + ph
                    if any(w in ctx for w in ["cover","letter","message","motivation","why"]):
                        await ta.fill(cover_letter or self._fallback_cover(profile))
                    elif cover_letter:
                        await ta.fill(cover_letter)
                except:
                    pass

            # Selects
            for sel in await page.query_selector_all("select"):
                try:
                    if not await sel.is_visible():
                        continue
                    name  = (await sel.get_attribute("name") or "").lower()
                    sid   = (await sel.get_attribute("id") or "").lower()
                    label = await self._get_label(page, sid)
                    ctx   = name + " " + sid + " " + label
                    opts  = [
                        (await o.inner_text()).strip()
                        for o in await sel.query_selector_all("option")
                    ]
                    chosen = self._pick_option(ctx, opts, profile)
                    if chosen:
                        await sel.select_option(label=chosen)
                except:
                    pass

            # Consent checkboxes
            for cb in await page.query_selector_all("input[type='checkbox']"):
                try:
                    if not await cb.is_visible():
                        continue
                    cbid = await cb.get_attribute("id") or ""
                    lel  = await page.query_selector(f"label[for='{cbid}']")
                    ltxt = (await lel.inner_text()).lower() if lel else ""
                    if any(w in ltxt for w in ["agree","consent","terms","privacy","accept"]):
                        if not await cb.is_checked():
                            await cb.click()
                except:
                    pass
        except Exception as e:
            print(f"    fill_fields: {e}")

    # ── Field → value mapping ──────────────────────────────────────────────────

    def _map_value(self, ctx, itype, profile, cover_letter):
        if itype == "email" or "email" in ctx:
            return profile.get("email","")
        if itype in ("tel","phone") or any(w in ctx for w in ["phone","mobile","contact"]):
            return profile.get("phone","")
        if "first" in ctx and "name" in ctx:
            return (profile.get("name","") or "").split()[0]
        if "last" in ctx and "name" in ctx:
            parts = (profile.get("name","") or "").split()
            return parts[-1] if len(parts)>1 else ""
        if "name" in ctx and "company" not in ctx and "job" not in ctx:
            return profile.get("name","")
        if any(w in ctx for w in ["experience","years","exp"]):
            return str(profile.get("experience_years",""))
        if any(w in ctx for w in ["notice","joining","availability"]):
            return str(profile.get("notice_period","30"))
        if any(w in ctx for w in ["current salary","current ctc","present"]):
            return str(profile.get("current_salary",""))
        if any(w in ctx for w in ["expected","desired"]):
            return str(profile.get("expected_salary",""))
        if any(w in ctx for w in ["city","location"]):
            locs = profile.get("preferred_locations",[])
            return locs[0] if locs else ""
        if "linkedin" in ctx:
            return profile.get("linkedin_url","")
        if any(w in ctx for w in ["portfolio","github","website"]):
            return profile.get("portfolio_url","")
        if any(w in ctx for w in ["cover","message","motivation"]):
            return cover_letter or self._fallback_cover(profile)
        return None

    # ── Screening questions ────────────────────────────────────────────────────

    async def _answer_screening(self, page, profile):
        try:
            groups = {}
            for radio in await page.query_selector_all("input[type='radio']"):
                try:
                    if not await radio.is_visible():
                        continue
                    name = await radio.get_attribute("name") or ""
                    groups.setdefault(name, []).append(radio)
                except:
                    pass

            for name, group in groups.items():
                if any([await r.is_checked() for r in group]):
                    continue
                parent = await group[0].evaluate_handle(
                    "el => el.closest('div,fieldset,section,li')")
                qctx = (await parent.inner_text()).lower() if parent else ""
                chosen = await self._pick_radio(qctx, group, profile)
                if chosen:
                    await chosen.check()

            # Number inputs
            for inp in await page.query_selector_all("input[type='number']"):
                try:
                    if not await inp.is_visible():
                        continue
                    if (await inp.input_value()).strip():
                        continue
                    ctx = (await inp.get_attribute("name") or "").lower()
                    if "experience" in ctx or "years" in ctx:
                        await inp.fill(str(profile.get("experience_years",0)))
                    elif "notice" in ctx:
                        await inp.fill(str(profile.get("notice_period",30)))
                    elif "salary" in ctx or "ctc" in ctx:
                        await inp.fill(str(profile.get("current_salary","")))
                except:
                    pass
        except Exception as e:
            print(f"  screening: {e}")

    async def _pick_radio(self, qctx, group, profile):
        options = []
        for r in group:
            val   = (await r.get_attribute("value") or "").lower()
            rid   = await r.get_attribute("id") or ""
            lel   = await r.page().query_selector(f"label[for='{rid}']") if rid else None
            label = (await lel.inner_text()).lower() if lel else val
            options.append((label, val, r))

        if any(w in qctx for w in ["sponsor","visa","require"]):
            for label, val, r in options:
                if "no" in label or "no" in val:
                    return r

        for label, val, r in options:
            if "yes" in label or "yes" in val or "true" in val or val == "1":
                return r

        return group[0] if group else None

    def _pick_option(self, ctx, opts, profile):
        real = [o for o in opts if o and o.lower() not in
                ("select","choose","--","---","please select","")]
        if not real:
            return ""
        if any(w in ctx for w in ["experience","years","exp"]):
            exp = profile.get("experience_years", 0)
            for o in real:
                nums = re.findall(r'\d+', o)
                if nums:
                    lo, hi = int(nums[0]), int(nums[-1]) if len(nums)>1 else int(nums[0])+2
                    if lo <= exp <= hi:
                        return o
        if any(w in ctx for w in ["notice","joining"]):
            notice = str(profile.get("notice_period","30"))
            for o in real:
                if notice in o:
                    return o
        return real[0]

    # ── Resume upload ──────────────────────────────────────────────────────────

    async def _upload_resume(self, page, profile):
        path = profile.get("resume_path","")
        if not path or not os.path.exists(path):
            return
        for sel in [
            "input[type='file'][name*='resume']",
            "input[type='file'][name*='cv']",
            "input[type='file'][accept*='pdf']",
            "input[type='file']",
        ]:
            try:
                el = await page.query_selector(sel)
                if el:
                    await el.set_input_files(path)
                    print(f"  Resume uploaded")
                    await page.wait_for_timeout(2000)
                    break
            except:
                pass

    # ── Advance form ───────────────────────────────────────────────────────────

    async def _advance_form(self, page) -> bool:
        for sel in [
            "button:has-text('Submit Application')",
            "button:has-text('Submit')",
            "input[type='submit']",
            "button:has-text('Next')",
            "button:has-text('Continue')",
            "button:has-text('Save & Next')",
            "button:has-text('Apply Now')",
            "button:has-text('Apply')",
            "button:has-text('Finish')",
            "button[type='submit']",
        ]:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible() and await btn.is_enabled():
                    label = (await btn.inner_text()).strip()
                    print(f"   [{label}]")
                    await btn.click()
                    await page.wait_for_timeout(3000)
                    return True
            except:
                continue
        return False

    # ── Success detection ──────────────────────────────────────────────────────

    async def _is_success(self, page) -> bool:
        for sel in [
            ":has-text('Application submitted')",
            ":has-text('Successfully applied')",
            ":has-text('applied successfully')",
            "[class*='success-modal']",
        ]:
            try:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    return True
            except:
                pass
        return False

    async def _check_success_text(self, page) -> bool:
        try:
            body = (await page.inner_text("body")).lower()
            return any(p in body for p in [
                "application submitted","thank you for applying",
                "successfully applied","application received",
            ])
        except:
            return False

    # ── Helpers ────────────────────────────────────────────────────────────────

    async def _find_btn(self, page, selectors):
        for sel in selectors:
            try:
                el = await page.query_selector(sel)
                if el and await el.is_visible():
                    return el
            except:
                continue
        return None

    async def _get_label(self, page, field_id) -> str:
        if not field_id:
            return ""
        try:
            lel = await page.query_selector(f"label[for='{field_id}']")
            return (await lel.inner_text()).lower() if lel else ""
        except:
            return ""

    def _fallback_cover(self, profile) -> str:
        name  = profile.get("name","")
        exp   = profile.get("experience_years",0)
        roles = profile.get("preferred_roles",["this role"])
        return (
            f"Dear Hiring Manager,\n\n"
            f"I am {name}, a professional with {exp}+ years of experience in "
            f"{roles[0] if roles else 'software development'}. "
            f"I am excited to apply for this position.\n\n"
            f"Best regards,\n{name}"
        )