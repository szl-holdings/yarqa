"""Browser qualification of the read-only classroom projection on a local Space."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

def check(base, executable):
    events = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable, headless=True)
        try:
            for width,height in ((1280,900),(390,844)):
                page = browser.new_page(viewport={"width":width,"height":height})
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.goto(base+"/student-lab/",wait_until="networkidle",timeout=15000)
                expect(page.locator("#status")).to_have_text("MEASURED · FROZEN REPORTS · SHA-256 verified")
                expect(page.locator("#metrics tr")).to_have_count(6)
                expect(page.locator("#query")).to_be_enabled()
                expect(page.locator("#lane")).to_be_enabled()
                page.locator("#lane").select_option("nemotron")
                page.locator("#query").select_option("0")
                expect(page.locator("#verdict")).to_have_text("ANSWER · admitted")
                expect(page.locator("#evidence")).to_contain_text("24.84000015258789")
                for index in range(8,13):
                    page.locator("#query").select_option(str(index))
                    expect(page.locator("#verdict")).to_have_text("ABSTAIN · no admitted answer")
                    expect(page.locator("#proposal")).to_contain_text("EXACT_SOURCE_IDENTITY_MISMATCH")
                    expect(page.locator("#source")).to_have_text("No measurement asserted.")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors, errors
                events.append({"viewport":[width,height],"six_lanes":True,"positive_answer":True,"five_rejections":True,"no_horizontal_overflow":True,"page_errors":len(errors)})
                page.close()
            page=browser.new_page()
            page.route("**/nemotron_report.json", lambda route: route.fulfill(status=200,content_type="application/json",body="{}"))
            page.goto(base+"/student-lab/",wait_until="networkidle",timeout=15000)
            expect(page.locator("#status")).to_contain_text("UNAVAILABLE · report integrity mismatch")
            assert page.locator("#controls").evaluate("(element) => element.disabled")
            expect(page.locator("#query")).to_be_disabled()
            expect(page.locator("#lane")).to_be_disabled()
            expect(page.locator("#metrics tr")).to_have_count(0)
            expect(page.locator("#verdict")).to_have_text("No verified result")
            page.close()
            return {"status":"PASS","scope":"local browser qualification of frozen report viewer; no live inference","browser":browser.version,"viewports":events,"changed_report_fail_closed":True}
        finally:
            browser.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",required=True)
    parser.add_argument("--chrome",required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    if not args.base.startswith("http://127.0.0.1:"):
        raise SystemExit("This harness accepts only a local rehearsal endpoint.")
    result=check(args.base.rstrip("/"),args.chrome)
    args.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,indent=2))
