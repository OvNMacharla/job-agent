# adapters/hirist.py
import asyncio
from playwright.async_api import Page

class HiristAdapter:
    def __init__(self, email: str, password: str):
        self.email = email
        self.password = password
        self.platform = "hirist"

    async def login(self, page: Page):
        print("🔐 Logging into Hirist...")
        await page.goto("https://www.hirist.tech/login")
        await page.wait_for_timeout(2000)

        try:
            # Fill email
            email_field = await page.query_selector("input[type='email'], input[name='email'], input[placeholder*='Email']")
            if email_field:
                await email_field.fill(self.email)

            # Fill password
            pass_field = await page.query_selector("input[type='password']")
            if pass_field:
                await pass_field.fill(self.password)

            # Submit
            submit_btn = await page.query_selector("button[type='submit']")
            if submit_btn:
                await submit_btn.click()

            await page.wait_for_timeout(3000)
            print("✅ Hirist login attempted — verify in browser if headless=False")

        except Exception as e:
            print(f"❌ Hirist login error: {e}")

    async def search_jobs(self, page: Page, role: str, location: str) -> list:
        print(f"🔍 Hirist: Searching '{role}' in '{location}'...")
        search_url = (
            f"https://www.hirist.tech/search"
            f"?q={role.replace(' ', '+')}"
            f"&location={location.replace(' ', '+')}"
        )
        await page.goto(search_url)
        await page.wait_for_timeout(3000)

        jobs = []

        # Scroll to load lazy-loaded listings
        for _ in range(3):
            await page.keyboard.press("End")
            await page.wait_for_timeout(1500)

        # Hirist job cards — adjust selectors if they update their HTML
        job_cards = await page.query_selector_all(".job-card, .jobCard, [class*='job-listing'], article")

        for card in job_cards[:20]:
            try:
                title_el   = await card.query_selector("h2, h3, .job-title, [class*='title']")
                company_el = await card.query_selector(".company-name, [class*='company']")
                location_el= await card.query_selector(".location, [class*='location']")
                link_el    = await card.query_selector("a")

                title   = (await title_el.inner_text()).strip()    if title_el    else "N/A"
                company = (await company_el.inner_text()).strip()  if company_el  else "N/A"
                loc     = (await location_el.inner_text()).strip() if location_el else "N/A"
                url     = await link_el.get_attribute("href")      if link_el     else None

                # Make relative URLs absolute
                if url and url.startswith("/"):
                    url = "https://www.hirist.tech" + url

                if url and title != "N/A":
                    jobs.append({
                        "title":    title,
                        "company":  company,
                        "location": loc,
                        "url":      url,
                        "source":   "hirist"
                    })
            except Exception as e:
                print(f"  ⚠️  Skipped a card: {e}")
                continue

        print(f"  📋 Found {len(jobs)} Hirist jobs")
        return jobs

    async def get_job_description(self, page: Page, job_url: str) -> str:
        try:
            await page.goto(job_url)
            await page.wait_for_timeout(2000)
            # Try common description containers
            for selector in [".job-description", "[class*='description']", ".jd-content", "main p"]:
                desc_el = await page.query_selector(selector)
                if desc_el:
                    return (await desc_el.inner_text()).strip()
        except Exception as e:
            print(f"  ⚠️  Could not fetch description: {e}")
        return ""

    async def apply(self, page: Page, job_url: str, profile: dict, cover_letter: str = "") -> bool:
        print(f"  📨 Hirist: Applying to {job_url[:60]}...")
        try:
            await page.goto(job_url)
            await page.wait_for_timeout(2000)

            # Look for Apply button
            apply_btn = None
            for selector in [
                "button:has-text('Apply')",
                "a:has-text('Apply Now')",
                "button:has-text('Apply Now')",
                "[class*='apply-btn']",
            ]:
                apply_btn = await page.query_selector(selector)
                if apply_btn:
                    break

            if not apply_btn:
                print("  ⏭️  No Apply button found — skipping")
                return False

            await apply_btn.click()
            await page.wait_for_timeout(2000)

            # Fill the application form
            await self._fill_application_form(page, profile, cover_letter)
            await page.wait_for_timeout(1000)

            # Submit
            submit_btn = await page.query_selector(
                "button:has-text('Submit'), button[type='submit'], button:has-text('Send Application')"
            )
            if submit_btn:
                await submit_btn.click()
                await page.wait_for_timeout(2000)
                print("  ✅ Application submitted on Hirist!")
                return True
            else:
                print("  ⚠️  Submit button not found")

        except Exception as e:
            print(f"  ❌ Hirist apply error: {e}")

        return False

    async def _fill_application_form(self, page: Page, profile: dict, cover_letter: str):
        """Fill Hirist application modal/form fields."""
        try:
            # Name
            name_field = await page.query_selector("input[name*='name'], input[placeholder*='Name']")
            if name_field:
                await name_field.fill(profile.get("name", ""))

            # Email
            email_field = await page.query_selector("input[type='email'], input[name*='email']")
            if email_field:
                await email_field.fill(profile.get("email", ""))

            # Phone
            phone_field = await page.query_selector("input[name*='phone'], input[placeholder*='Phone']")
            if phone_field:
                await phone_field.fill(profile.get("phone", ""))

            # Cover letter / message
            cover_field = await page.query_selector(
                "textarea[name*='cover'], textarea[placeholder*='cover'], textarea[name*='message']"
            )
            if cover_field and cover_letter:
                await cover_field.fill(cover_letter)

            # Experience
            exp_field = await page.query_selector("input[name*='experience'], input[placeholder*='experience']")
            if exp_field:
                await exp_field.fill(str(profile.get("experience_years", 0)))

            await page.wait_for_timeout(500)

        except Exception as e:
            print(f"  ⚠️  Hirist form fill warning: {e}")