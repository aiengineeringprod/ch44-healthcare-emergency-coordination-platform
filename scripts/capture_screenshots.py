#!/usr/bin/env python3
"""Drives the RUNNING stack (web on port 3044) with Chromium and writes PNGs to docs/screenshots/.

The screenshots show the working app: a real coordination run is started through the UI, actions are approved
and executed through the UI, and the Knowledge Base, audit and Swagger pages are captured from live data.

Usage (after `docker compose up -d --build` is healthy):
    python3 scripts/capture_screenshots.py [--base http://localhost:3044]
Requires: pip install -r scripts/requirements-screenshots.txt && playwright install chromium
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
VIEW = {"width": 1440, "height": 900}


def shot(page: Page, name: str, full: bool = True) -> None:
    page.wait_for_timeout(900)  # let entrance animations settle
    page.screenshot(path=str(OUT / name), full_page=full)
    print(f"captured {name}")


def goto(page: Page, base: str, path: str) -> None:
    page.goto(f"{base}{path}", wait_until="networkidle")
    page.wait_for_selector("main h1", timeout=20000)


def run(base: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=VIEW, device_scale_factor=1)
        page.emulate_media(reduced_motion="reduce")  # stable frames for documentation

        goto(page, base, "/")
        expect(page.get_by_text("Operational dashboard")).to_be_visible()
        shot(page, "01-dashboard.png")

        goto(page, base, "/coordination")
        page.get_by_label("Incident title").fill("Surge drill: CT backlog and ward beds")
        page.get_by_test_id("start-run").click()
        page.wait_for_url("**/coordination/runs/**", timeout=20000)
        page.wait_for_selector("[data-testid='action-row']", timeout=30000)
        expect(page.get_by_test_id("stepper")).to_be_visible()
        page.wait_for_function(
            "() => document.querySelectorAll('[data-testid=\"action-row\"]').length >= 3", timeout=30000)
        page.wait_for_timeout(1500)
        shot(page, "02-primary-workflow-run.png")
        shot(page, "03-approval-gate.png")

        # Approve the reassignment as incident commander, then approve the bed allocation as bed manager.
        for action_type in ("reassign staff", "MEDW-201"):
            row = page.locator("[data-testid='action-row']", has_text=action_type).first
            row.get_by_role("button", name="Approve as").first.click()
            page.wait_for_timeout(1200)
        page.wait_for_timeout(800)
        shot(page, "04-approval-token-issued.png")

        # Execute the reassignment as the requester, then the dependent allocation.
        row = page.locator("[data-testid='action-row']", has_text="reassign staff").first
        row.get_by_role("button", name="Execute as requester").click()
        page.wait_for_timeout(1500)
        row = page.locator("[data-testid='action-row']", has_text="MEDW-201").first
        row.get_by_role("button", name="Execute as requester").click()
        page.wait_for_timeout(1800)
        shot(page, "05-execution-succeeded.png")

        goto(page, base, "/approvals")
        shot(page, "06-approvals-queue.png")

        goto(page, base, "/resources")
        shot(page, "07-resources.png")

        goto(page, base, "/transfers")
        page.get_by_label("Transport booked").check()
        page.get_by_role("button", name="Create draft").click()
        page.wait_for_timeout(1200)
        shot(page, "08-transfer-checklist.png")

        # Audit needs audit:read, so the governance auditor role is selected for this page.
        goto(page, base, "/")
        page.get_by_label("Demo role").select_option("governance_auditor")
        page.wait_for_timeout(1500)
        goto(page, base, "/audit")
        expect(page.get_by_test_id("chain-valid")).to_have_text("valid", timeout=15000)
        shot(page, "09-audit-trail.png")

        goto(page, base, "/")
        page.get_by_label("Demo role").select_option("incident_commander")
        page.wait_for_timeout(1500)
        goto(page, base, "/ingestion")
        page.get_by_role("button", name="Search").click()
        page.wait_for_timeout(800)
        shot(page, "10-ingestion-knowledge-search.png")

        goto(page, base, "/kb/glossary")
        shot(page, "11-kb-term-glossary.png")

        goto(page, base, "/kb/about")
        shot(page, "12-kb-about-this-project.png")

        goto(page, base, "/kb/tools")
        shot(page, "13-kb-tools-and-frameworks.png")

        goto(page, base, "/kb/explain")
        shot(page, "14-kb-explain-the-code.png")

        goto(page, base, "/kb/api")
        expect(page.get_by_test_id("api-op").first).to_be_visible(timeout=15000)
        shot(page, "15-kb-api-reference.png")

        goto(page, base, "/kb/check")
        for q in page.get_by_test_id("question").all():
            q.locator("button.quiz-option").nth(0).click()
        expect(page.get_by_test_id("score")).to_contain_text("Score:")
        shot(page, "16-kb-check-my-understanding.png")

        swagger = browser.new_page(viewport=VIEW)
        swagger.emulate_media(reduced_motion="reduce")
        swagger.goto(f"{base}/docs", wait_until="networkidle")
        swagger.wait_for_selector(".swagger-ui", timeout=30000)
        swagger.wait_for_timeout(1200)
        shot(swagger, "17-swagger-ui.png", full=False)
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:3044")
    args = parser.parse_args()
    started = time.time()
    try:
        run(args.base)
    except Exception as exc:  # noqa: BLE001
        print(f"capture failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"done in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
