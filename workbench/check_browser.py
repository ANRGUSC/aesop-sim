# SPDX-License-Identifier: BSD-3-Clause
"""Optional browser smoke test against a running local workbench with placed demos."""
import os
import json

from playwright.sync_api import expect, sync_playwright


def check(page):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(os.getenv("AESOP_URL", "http://127.0.0.1:8787"))
    expect(page.locator("#protocols button")).to_have_count(23)
    page.locator("#generator input").first.fill("26")
    page.get_by_role("button", name="Random", exact=True).click()
    page.click("#add")
    expect(page.locator("#map .board").last).to_have_text("AA")
    page.locator("#generator input").first.fill("256")
    page.get_by_role("button", name="Grid", exact=True).click()
    expect(page.locator("#map .board")).to_have_count(256)
    expect(page.locator("#map .board").last).to_have_text("IV")
    expect(page.locator("#add")).to_be_disabled()
    page.get_by_label("Senders · comma separated").fill("IV")
    page.get_by_label("Duration · s").fill("1")
    page.get_by_label("Period · ms").fill("1000")
    page.click("#run")
    expect(page.locator("#chart button")).to_have_count(256, timeout=15000)
    assert page.evaluate("playback.timed[0].node") == "IV"
    page.reload()
    expect(page.locator("#protocols button")).to_have_count(23)
    page.click("#mapIn")
    expect(page.locator("#map")).to_have_attribute("data-scale", "33.5 × 20.1 m")
    page.click("#add")
    page.get_by_role("button", name="Push-Sum", exact=True).click()
    expect(page.locator("#heading")).to_have_text("Push-Sum")
    if page.input_value("#engine") == "ns3":
        page.get_by_label("Duration · s").fill("1")
        page.get_by_role("spinbutton", name="Node A", exact=True).fill("8")
        page.locator("#coords input").first.fill("14")
        page.keyboard.press("Tab")
        page.click("#run")
        expect(page.locator("#replayGuide")).to_contain_text("PHY attempts")
        expect(page.locator("#related")).to_contain_text("acked")
        expect(page.locator("#messageData")).to_contain_text("sum 1024")
        page.click("#design")
        page.select_option("#engine", "placed")
        expect(page.locator("#neighbors")).to_be_visible()
        expect(page.locator("#coords input").first).to_have_value("14")
        expect(page.get_by_role("spinbutton", name="Node A", exact=True)).to_have_value("8")
        expect(page.get_by_label("Duration · s")).to_have_value("1")
        page.get_by_label("Duration · s").fill("16")
    expect(page.locator("#neighbors")).to_be_visible()
    page.locator("#coords input").first.fill("-25")
    page.keyboard.press("Tab")
    expect(page.locator("#coords input").last).to_be_focused()
    expect(page.locator("#neighbors")).to_contain_text("0.0%")
    page.locator("#coords input").first.fill("15")
    page.keyboard.press("Tab")
    page.click("#run")
    expect(page.locator("#messageData")).to_contain_text("Transfer 1")
    expect(page.locator("#seedHint")).to_be_visible()
    paths = page.evaluate("""() => playback.timed
        .filter(r => r.event === 'rx' && r.ms === 210)
        .map(r => r.title).sort()""")
    assert paths == ["A → B · rx", "B → C · rx", "C → A · rx"], paths
    page.fill("#rangeStart", "190")
    page.fill("#rangeEnd", "220")
    page.click("#applyRange")
    timeline = page.locator("#timeline")
    timeline.scroll_into_view_if_needed()
    box = timeline.bounding_box()
    # A's first send is at 200 ms, one third of this interval.
    x = box["x"] + 40 + (box["width"] - 56) / 3
    y = box["y"] + 45
    page.mouse.move(x, y)
    expect(page.locator("#tip")).to_contain_text("Transfer 1")
    page.mouse.down()
    page.mouse.move(x + 120, y)
    page.mouse.up()
    assert float(page.input_value("#rangeStart")) <= 200
    assert 200 < float(page.input_value("#rangeEnd")) < 220
    page.click("#fullRange")
    for speed in ["0.1", "1", "4"]:
        page.select_option("#speed", speed)
        before = float(page.input_value("#seek"))
        page.click("#play")
        page.wait_for_function("t => document.getElementById('seek').valueAsNumber > t", arg=before)
        page.click("#play")
    page.click("#design")
    page.get_by_role("button", name="Radio broadcast", exact=True).click()
    expect(page.locator(".board")).to_have_count(7)
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Two-phase commit", exact=True).click()
    page.get_by_role("spinbutton", name="Node R", exact=True).fill("1")
    page.click("#run")
    expect(page.locator("#log")).to_contain_text("COMMIT")
    expect(page.locator("#speed")).to_have_value("0.001")
    expect(page.locator("#runSeed")).to_have_text("Seed 41")
    with page.expect_request("**/run") as request:
        page.click("#rerun")
    scenario = json.loads(request.value.post_data)
    assert 1 <= scenario["seed"] <= 4294944442 and scenario["seed"] != 41
    assert scenario["inputs"]["R"] == 1
    expect(page.locator("#runSeed")).to_have_text(f"Seed {scenario['seed']}")
    expect(page.locator("#log")).to_contain_text("COMMIT")
    page.click("#previousRun")
    expect(page.locator("#runSeed")).to_have_text("Seed 41")
    page.click("#history")
    expect(page.locator("#exports button").first).to_contain_text("Two-phase commit")
    expect(page.locator("#exports button").first).to_contain_text(f"seed {scenario['seed']}")
    expect(page.locator("#rerun")).to_be_hidden()
    expect(page.locator("#log")).to_be_hidden()
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("AESOP_BROWSER"))
        check(browser.new_page(viewport={"width": 1280, "height": 760}))
        browser.close()
