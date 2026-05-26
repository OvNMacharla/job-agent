# adapters/linkedin.py

import asyncio
import random
from playwright.async_api import Page


class LinkedInAdapter:

    def __init__(
        self,
        email: str,
        password: str
    ):

        self.email = email
        self.password = password
        self.platform = "linkedin"
        self.applied_urls = set()

    # =====================================================
    # LOGIN
    # =====================================================

    async def login(
        self,
        page: Page
    ):

        print(
            " Logging into LinkedIn..."
        )

        await page.goto(
            "https://www.linkedin.com/login",
            wait_until="domcontentloaded"
        )

        await page.wait_for_selector(
            "#username"
        )

        await page.fill(
            "#username",
            self.email
        )

        await page.fill(
            "#password",
            self.password
        )

        await asyncio.sleep(
            random.uniform(1, 2)
        )

        await page.click(
            "button[type='submit']"
        )

        await page.wait_for_timeout(
            5000
        )

        if (
            "feed" in page.url
            or "mynetwork" in page.url
        ):

            print(
                " LinkedIn login successful"
            )

        elif "checkpoint" in page.url:

            print(
                " LinkedIn security check detected"
            )

            print(
                "Solve manually in browser..."
            )

            await page.wait_for_url(
                "**/feed**",
                timeout=120000
            )

        else:

            print(
                "LinkedIn login may have failed"
            )

    # =====================================================
    # SEARCH JOBS
    # =====================================================

    async def search_jobs(
        self,
        page: Page,
        role: str,
        location: str,
        pages: int = 3
    ) -> list:

        print(
            f" LinkedIn: Searching "
            f"'{role}' in '{location}'..."
        )

        jobs = []
        seen_urls = set()

        for page_no in range(1, pages + 1):

            try:

                search_url = (

                    f"https://www.linkedin.com/jobs/search/"
                    f"?keywords={role.replace(' ', '%20')}"
                    f"&location={location.replace(' ', '%20')}"
                    f"&f_LF=f_AL"
                    f"&sortBy=DD"
                    f"&start={(page_no - 1) * 25}"
                )

                print(
                    f" Opening page {page_no}"
                )

                await page.goto(
                    search_url,
                    wait_until="domcontentloaded",
                    timeout=60000
                )

                await page.wait_for_timeout(
                    5000
                )

                # =========================================
                # SCROLL
                # =========================================

                for _ in range(5):

                    await page.mouse.wheel(
                        0,
                        4000
                    )

                    await asyncio.sleep(
                        random.uniform(
                            1,
                            2
                        )
                    )

                # =========================================
                # EXTRACT DATA USING JS
                # =========================================

                raw_jobs = await page.evaluate(
                    """
                    () => {

                        const cards =
                            document.querySelectorAll(
                                '.jobs-search__results-list li'
                            );

                        const results = [];

                        cards.forEach(card => {

                            try {

                                const title =
                                    card.querySelector(
                                        '.base-search-card__title'
                                    )?.innerText?.trim() || 'N/A';

                                const company =
                                    card.querySelector(
                                        '.base-search-card__subtitle'
                                    )?.innerText?.trim() || 'N/A';

                                const location =
                                    card.querySelector(
                                        '.job-search-card__location'
                                    )?.innerText?.trim() || 'N/A';

                                const url =
                                    card.querySelector(
                                        'a.base-card__full-link'
                                    )?.href || null;

                                const posted =
                                    card.querySelector(
                                        'time'
                                    )?.innerText?.trim() || 'N/A';

                                if (url) {

                                    results.push({

                                        title,

                                        company,

                                        location,

                                        posted,

                                        url,

                                        source: 'linkedin',

                                        easy_apply: true
                                    });
                                }

                            } catch(e) {}
                        });

                        return results;
                    }
                    """
                )

                # =========================================
                # REMOVE DUPLICATES
                # =========================================

                for job in raw_jobs:

                    if (
                        job["url"]
                        not in seen_urls
                    ):

                        seen_urls.add(
                            job["url"]
                        )

                        jobs.append(job)

            except Exception as e:

                print(
                    f" Search error: {e}"
                )

        print(
            f" Found {len(jobs)} "
            f"LinkedIn jobs"
        )

        return jobs[:50]

    # =====================================================
    # GET JOB DESCRIPTION
    # =====================================================

    async def get_job_description(
        self,
        page: Page,
        job_url: str
    ) -> str:

        try:

            await page.goto(
                job_url,
                wait_until="domcontentloaded"
            )

            await page.wait_for_timeout(
                3000
            )

            selectors = [

                ".description__text",

                ".jobs-description",

                ".jobs-box__html-content",

                ".jobs-description-content",
            ]

            for selector in selectors:

                try:

                    el = (
                        await page.query_selector(
                            selector
                        )
                    )

                    if el:

                        text = (
                            await el.inner_text()
                        ).strip()

                        if len(text) > 100:
                            return text

                except:
                    pass

        except Exception as e:

            print(
                f"Description fetch failed: {e}"
            )

        return ""

    # =====================================================
    # APPLY
    # =====================================================

    async def apply(
        self,
        page: Page,
        job_url: str,
        profile: dict,
        cover_letter: str = ""
    ) -> str:

        if job_url in self.applied_urls:
            return "skipped"

        print(
            f" Applying to LinkedIn job..."
        )

        try:

            await page.goto(
                job_url,
                wait_until="domcontentloaded"
            )

            await page.wait_for_timeout(
                4000
            )

            body = (
                await page.inner_text("body")
            ).lower()

            if (
                "applied" in body
                or "application submitted"
                in body
            ):

                print(
                    "Already applied"
                )

                self.applied_urls.add(
                    job_url
                )

                return "skipped"

            # =============================================
            # EASY APPLY BUTTON
            # =============================================

            easy_apply_btn = (
                await page.query_selector(
                    "button.jobs-apply-button"
                )
            )

            if not easy_apply_btn:

                print(
                    " No Easy Apply button"
                )

                return "skipped"

            await easy_apply_btn.click()

            await page.wait_for_timeout(
                3000
            )

            # =============================================
            # MULTI STEP FLOW
            # =============================================

            max_steps = 10

            for step in range(max_steps):

                print(
                    f" LinkedIn step "
                    f"{step + 1}"
                )

                await self._fill_form_fields(
                    page,
                    profile,
                    cover_letter
                )

                await page.wait_for_timeout(
                    1500
                )

                # =========================================
                # SUCCESS
                # =========================================

                if await self._is_success(
                    page
                ):

                    print(
                        " Application submitted"
                    )

                    self.applied_urls.add(
                        job_url
                    )

                    return "applied"

                # =========================================
                # BUTTONS
                # =========================================

                buttons = [

                    "button[aria-label='Continue to next step']",

                    "button[aria-label='Review your application']",

                    "button[aria-label='Submit application']",

                    "button:has-text('Next')",

                    "button:has-text('Review')",

                    "button:has-text('Submit')",
                ]

                clicked = False

                for selector in buttons:

                    try:

                        btn = (
                            await page.query_selector(
                                selector
                            )
                        )

                        if (
                            btn
                            and await btn.is_visible()
                        ):

                            txt = (
                                await btn.inner_text()
                            ).strip()

                            print(
                                f" Clicking {txt}"
                            )

                            await btn.click()

                            clicked = True

                            await page.wait_for_timeout(
                                3000
                            )

                            break

                    except:
                        pass

                if not clicked:

                    print(
                        " No navigation button"
                    )

                    break

            return "failed"

        except Exception as e:

            print(
                f" LinkedIn apply error: {e}"
            )

            return "failed"

    # =====================================================
    # FILL FORM FIELDS
    # =====================================================

    async def _fill_form_fields(
        self,
        page: Page,
        profile: dict,
        cover_letter: str
    ):

        try:

            # =============================================
            # PHONE
            # =============================================

            phone_selectors = [

                "input[id*='phone']",

                "input[name*='phone']",

                "input[type='tel']",
            ]

            for selector in phone_selectors:

                try:

                    el = (
                        await page.query_selector(
                            selector
                        )
                    )

                    if (
                        el
                        and await el.is_visible()
                    ):

                        await el.fill(
                            profile.get(
                                "phone",
                                ""
                            )
                        )

                except:
                    pass

            # =============================================
            # EXPERIENCE
            # =============================================

            exp_fields = (
                await page.query_selector_all(
                    "input"
                )
            )

            for field in exp_fields:

                try:

                    if not await field.is_visible():
                        continue

                    name = (
                        await field.get_attribute(
                            "name"
                        )
                        or ""
                    ).lower()

                    if (
                        "experience"
                        in name
                    ):

                        await field.fill(
                            str(
                                profile.get(
                                    "experience_years",
                                    2
                                )
                            )
                        )

                except:
                    pass

            # =============================================
            # COVER LETTER
            # =============================================

            textareas = (
                await page.query_selector_all(
                    "textarea"
                )
            )

            for ta in textareas:

                try:

                    if not await ta.is_visible():
                        continue

                    await ta.fill(
                        cover_letter
                        or
                        "I am interested in this role."
                    )

                except:
                    pass

            # =============================================
            # DROPDOWNS
            # =============================================

            selects = (
                await page.query_selector_all(
                    "select"
                )
            )

            for select in selects:

                try:

                    if not await select.is_visible():
                        continue

                    options = (
                        await select.query_selector_all(
                            "option"
                        )
                    )

                    for option in options:

                        txt = (
                            (
                                await option.inner_text()
                            ).lower()
                        )

                        if (
                            "yes" in txt
                            or "immediate" in txt
                        ):

                            await select.select_option(
                                label=
                                await option.inner_text()
                            )

                            break

                except:
                    pass

            # =============================================
            # RADIO BUTTONS
            # =============================================

            radios = (
                await page.query_selector_all(
                    "input[type='radio']"
                )
            )

            for radio in radios:

                try:

                    if await radio.is_visible():

                        value = (
                            await radio.get_attribute(
                                "value"
                            )
                            or ""
                        ).lower()

                        if value in [
                            "yes",
                            "true",
                            "1"
                        ]:

                            await radio.check()

                except:
                    pass

            # =============================================
            # CHECKBOXES
            # =============================================

            checkboxes = (
                await page.query_selector_all(
                    "input[type='checkbox']"
                )
            )

            for cb in checkboxes:

                try:

                    if (
                        await cb.is_visible()
                        and not await cb.is_checked()
                    ):

                        await cb.click()

                except:
                    pass

            # =============================================
            # RESUME UPLOAD
            # =============================================

            upload_selectors = [

                "input[type='file']",

                "input[name*='resume']",

                "input[name*='upload']",
            ]

            for selector in upload_selectors:

                try:

                    el = (
                        await page.query_selector(
                            selector
                        )
                    )

                    if (
                        el
                        and await el.is_visible()
                    ):

                        resume_path = (
                            profile.get(
                                "resume"
                            )
                        )

                        if resume_path:

                            await el.set_input_files(
                                resume_path
                            )

                            print(
                                " Resume uploaded"
                            )

                            await page.wait_for_timeout(
                                2000
                            )

                except:
                    pass

        except Exception as e:

            print(
                f"⚠️ Form fill warning: {e}"
            )

    # =====================================================
    # SUCCESS DETECTION
    # =====================================================

    async def _is_success(
        self,
        page: Page
    ) -> bool:

        try:

            body = (
                await page.inner_text(
                    "body"
                )
            ).lower()

            success_texts = [

                "application submitted",

                "successfully applied",

                "application sent",

                "you applied",

                "thank you for applying",
            ]

            return any(
                text in body
                for text in success_texts
            )

        except:
            return False