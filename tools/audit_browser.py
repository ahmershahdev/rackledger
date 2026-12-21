"""Browser checks against the isolated audit stack."""

import asyncio
import json
import struct
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


async def browser_checks(endpoint, accounts, artifacts, rounds):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        errors = []

        async def layout(page):
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
                f"Horizontal page overflow at {page.viewport_size}: {page.url}"
            )

        async def operator(account, width):
            project, token, _ = account
            context = await browser.new_context(viewport={"width": width, "height": 900})
            page = await context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(endpoint + "/login")
            await page.get_by_label("Access token").fill(token)
            await page.get_by_role("button", name="Connect workspace").click()
            await expect(page.get_by_role("heading", name="Deployment overview")).to_be_visible()
            await expect(page.locator(".row-title").first).to_have_text(project)
            await expect(page.get_by_text(f"Project {project}", exact=True)).to_be_visible()
            await layout(page)
            await page.get_by_role("link", name="Next page").click()
            await expect(page.locator(".row-title")).to_have_count(min(25, rounds - 25))
            await page.get_by_role("link", name="Overview").first.click()
            dropdown = page.get_by_label("Status")
            await expect(dropdown).to_have_css("color-scheme", "dark")
            await expect(dropdown).to_have_css("appearance", "none")
            await page.get_by_label("Status").select_option("failed")
            await page.get_by_role("button", name="Filter").click()
            await expect(page.locator("tbody .status").first).to_have_text("Failed")
            await page.get_by_label("Search server or image").fill("no-such-server")
            await page.get_by_role("button", name="Filter").click()
            await expect(page.get_by_text("No deployments match your filters.")).to_be_visible()
            await page.get_by_role("link", name="Clear").click()
            await page.locator(".row-title").first.click()
            await expect(page.get_by_role("heading", name=project)).to_be_visible()
            await expect(page.get_by_text("Chain verified", exact=True)).to_be_visible()
            await expect(page.get_by_role("heading", name="Execution steps")).to_be_visible()
            await layout(page)
            detail_url = page.url
            await page.get_by_role("link", name="About", exact=True).click()
            await expect(page.get_by_role("heading", name="About RackLedger")).to_be_visible()
            await layout(page)
            await page.get_by_role("button", name="Sign out").click()
            await expect(page.get_by_text("Sample workspace", exact=True)).to_be_visible()
            response = await page.goto(detail_url)
            assert response.status == 404
            await expect(page.get_by_role("heading", name="Page not found")).to_be_visible()
            await context.close()
            return detail_url

        detail_urls = await asyncio.gather(
            *(
                operator(account, width)
                for account, width in zip(accounts, (320, 375, 768, 1024, 1440), strict=True)
            )
        )
        context = await browser.new_context(viewport={"width": 1440, "height": 1000})
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        response = await page.goto(endpoint)
        assert response.status == 200
        await expect(page.get_by_role("heading", name="Deployment overview")).to_be_visible()
        await expect(page.get_by_role("link", name="ahmershah.dev", exact=True)).to_have_attribute(
            "href", "https://ahmershah.dev"
        )
        await expect(page.get_by_role("link", name="support@ahmershah.dev")).to_have_attribute(
            "href", "mailto:support@ahmershah.dev"
        )
        await layout(page)
        await page.screenshot(path=artifacts / "overview.png", full_page=True)
        await page.locator(".row-title").first.click()
        await page.screenshot(path=artifacts / "deployment.png", full_page=True)
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.goto(endpoint)
        await layout(page)
        await page.screenshot(path=artifacts / "mobile.png", full_page=True)
        await page.goto(endpoint + "/about")
        metadata = await page.evaluate("""() => ({
            title: document.title,
            description: document.querySelector('meta[name=description]').content,
            canonical: document.querySelector('link[rel=canonical]').href,
            og: document.querySelector('meta[property="og:url"]').content,
            ogTitle: document.querySelector('meta[property="og:title"]').content,
            image: document.querySelector('meta[property="og:image"]').content,
            schema: [...document.querySelectorAll('script[type="application/ld+json"]')]
                .map(node => JSON.parse(node.textContent))
        })""")
        assert metadata["title"] == metadata["ogTitle"]
        assert metadata["canonical"] == metadata["og"]
        assert metadata["description"] and metadata["image"]
        image_url = urlsplit(metadata["image"])
        image = await context.request.get(endpoint + image_url.path + "?" + image_url.query)
        assert image.ok and struct.unpack(">II", (await image.body())[16:24]) == (1200, 630)
        assert {item["@type"] for item in metadata["schema"]} == {
            "SoftwareApplication",
            "BreadcrumbList",
        }
        await page.wait_for_function("navigator.serviceWorker.controller !== null")
        cached = await page.evaluate("""async () => {
            const cache = await caches.open((await caches.keys()).find(
                name => name.startsWith("rackledger-offline-")));
            return (await cache.keys()).map(request => new URL(request.url).pathname);
        }""")
        assert set(cached) == {"/offline", "/static/app.css"}
        await context.set_offline(True)
        await expect(page.get_by_role("status")).to_contain_text("You’re offline")
        await page.goto(endpoint)
        await expect(page.get_by_role("heading", name="You're offline.")).to_be_visible()
        await context.set_offline(False)
        await expect(page.get_by_role("heading", name="Deployment overview")).to_be_visible(
            timeout=20000
        )
        await page.goto(endpoint + "/login")
        await page.get_by_label("Access token").fill("invalid")
        await page.get_by_role("button", name="Connect workspace").click()
        await expect(page.get_by_role("alert")).to_contain_text("Invalid access token")
        await page.get_by_label("Access token").fill(accounts[0][1])
        await page.get_by_role("button", name="Connect workspace").click()
        response = await page.goto(detail_urls[1])
        assert response.status == 404
        await page.set_viewport_size({"width": 320, "height": 900})
        headers = {"X-Auth-Token": accounts[0][1]}
        attack = '<img src=x onerror="window.injected=1"> ' + "x" * 80
        created = await context.request.post(
            endpoint + "/v1/servers",
            headers=headers,
            data={
                "name": attack,
            },
        )
        assert created.status == 201
        server = (await created.json())["id"]
        created = await context.request.post(
            endpoint + "/v1/deployments",
            headers=headers,
            data={
                "server_id": server,
                "image": "i" * 256,
                "source": "stress",
            },
        )
        assert created.status == 201
        identifier = (await created.json())["id"]
        for key, kind, payload in (
            ("start", "state", {"state": "running"}),
            (
                "step",
                "step",
                {
                    "order": 0,
                    "name": "x" * 128,
                    "state": "failed",
                    "duration": 1,
                    "error": "e" * 4096,
                },
            ),
            ("finish", "state", {"state": "failed", "error": "e" * 4096}),
        ):
            result = await context.request.post(
                endpoint + f"/v1/deployments/{identifier}/events",
                headers=headers,
                data={"id": "browser-" + key, "kind": kind, "payload": payload},
            )
            assert result.status == 201
        await page.goto(endpoint)
        await page.get_by_label("Search server or image").fill(attack)
        await page.get_by_role("button", name="Filter").click()
        await expect(page.locator(".row-title")).to_have_text(attack)
        await layout(page)
        await page.locator(".row-title").click()
        await expect(page.get_by_role("heading", name=attack)).to_be_visible()
        await layout(page)
        assert await page.evaluate("window.injected === undefined")
        assert (await context.request.post(endpoint + "/logout", form={})).status == 403
        await context.close()
        csp_context = await browser.new_context(service_workers="block")
        csp_page = await csp_context.new_page()

        async def inject_script(route):
            response = await route.fetch()
            html = (await response.text()).replace(
                "</body>", "<script>window.cspProbe = true;</script></body>"
            )
            await route.fulfill(response=response, body=html)

        await csp_page.route("**/about", inject_script)
        violations = []
        csp_page.on("console", lambda message: violations.append(message.text))
        await csp_page.goto(endpoint + "/about")
        assert await csp_page.evaluate("window.cspProbe === undefined")
        assert any("Content Security Policy" in message for message in violations)
        await csp_context.close()
        await browser.close()
        assert not errors, errors
        print(
            json.dumps(
                {
                    "browser": "Chromium",
                    "operators": len(accounts),
                    "viewports": [320, 375, 390, 768, 1024, 1440],
                    "errors": errors,
                }
            )
        )


async def cross_browser_checks(endpoint):
    async with async_playwright() as playwright:
        for engine in (playwright.firefox, playwright.webkit):
            browser = await engine.launch(headless=True)
            for width in (320, 1440):
                context = await browser.new_context(viewport={"width": width, "height": 900})
                page = await context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                response = await page.goto(endpoint)
                assert response.status == 200
                await expect(page.get_by_role("heading", name="Deployment overview")).to_be_visible()
                await page.get_by_label("Status").select_option("failed")
                await page.get_by_role("button", name="Filter").click()
                await expect(page.locator("tbody .status").first).to_have_text("Failed")
                await page.locator(".row-title").first.click()
                await expect(page.get_by_text("Chain verified", exact=True)).to_be_visible()
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                await page.get_by_role("link", name="About", exact=True).click()
                await expect(page.get_by_role("heading", name="About RackLedger")).to_be_visible()
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
                await context.close()
            await browser.close()
            print(json.dumps({"browser": engine.name, "viewports": [320, 1440], "errors": []}))
