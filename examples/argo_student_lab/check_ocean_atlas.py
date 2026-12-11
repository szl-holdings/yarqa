"""Rehearse linked WebGL and SVG views, and verify fail-closed report handling."""
import argparse
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

def check(base, chrome):
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=chrome,headless=True,args=["--use-angle=swiftshader","--enable-unsafe-swiftshader"])
        checks=[]
        try:
            for w,h in ((1280,900),(390,844)):
                page=browser.new_page(viewport={"width":w,"height":h})
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(base+"/student-lab/atlas/",wait_until="networkidle",timeout=20000)
                expect(page.locator("#status")).to_have_text("MEASURED · ATLAS SHA-256 VERIFIED")
                expect(page.locator("#sceneStatus")).to_contain_text("3D renderer ready")
                expect(page.locator("#scene canvas")).to_be_visible()
                expect(page.locator("#plot circle[role=button]")).to_have_count(54)
                expect(page.locator("#map [role=button]")).to_have_count(5)
                expect(page.locator("#graph .evidence-node")).to_have_count(4)
                expect(page.locator("#details")).to_contain_text("24.84000015258789")
                before=hashlib.sha256(page.locator("#scene canvas").screenshot()).hexdigest()
                page.locator("#yaw").evaluate("(el)=>{el.value='-65';el.dispatchEvent(new Event('input'))}")
                after=hashlib.sha256(page.locator("#scene canvas").screenshot()).hexdigest()
                assert before!=after,"3D azimuth did not change rendering"
                page.locator("#level").select_option("50:53")
                expect(page.locator("#details")).to_contain_text("1975")
                page.locator("#variable").select_option("PSAL")
                expect(page.locator("#plot")).to_contain_text("Adjusted salinity (psu)")
                page.locator("#plot circle[role=button]").first.focus()
                page.keyboard.press("Enter")
                expect(page.locator("#level")).to_have_value("50:0")
                page.locator("#profile").select_option("1")
                expect(page.locator("#plot")).to_contain_text("ABSTAIN")
                expect(page.locator("#plot circle[role=button]")).to_have_count(0)
                expect(page.locator("#details")).to_contain_text('"measurement": null')
                expect(page.locator("#graph")).to_contain_text("ABSTAIN")
                expect(page.locator("#level")).to_be_disabled()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not errors,errors
                checks.append({"viewport":[w,h],"webgl_rendered":True,"rotation_changed_pixels":True,"54_points":True,"5_profiles":True,"linked_selection":True,"keyboard_selection":True,"abstention":True,"no_overflow":True,"page_errors":len(errors)})
                page.close()
            page=browser.new_page()
            page.route("**/lib/three.min.js",lambda r:r.abort())
            page.goto(base+"/student-lab/atlas/",wait_until="networkidle",timeout=15000)
            expect(page.locator("#sceneStatus")).to_contain_text("3D unavailable")
            expect(page.locator("#plot circle[role=button]")).to_have_count(54)
            expect(page.locator("#profile")).to_be_enabled()
            page.locator("#profile").select_option("2")
            expect(page.locator("#plot")).to_contain_text("ABSTAIN")
            page.close()
            page=browser.new_page()
            page.route("**/atlas.json",lambda r:r.fulfill(status=200,content_type="application/json",body="{}"))
            page.goto(base+"/student-lab/atlas/",wait_until="networkidle",timeout=15000)
            expect(page.locator("#status")).to_contain_text("UNAVAILABLE · atlas integrity mismatch")
            expect(page.locator("#profile")).to_be_disabled()
            expect(page.locator("#plot circle")).to_have_count(0)
            expect(page.locator("#scene canvas")).to_have_count(0)
            page.close()
            return {"status":"PASS","browser":browser.version,"scope":"local software-rendered WebGL and linked SVG; not GPU performance or deployed runtime","viewports":checks,"2d_fallback_pass":True,"tampered_atlas_fail_closed":True}
        finally:
            browser.close()

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base",required=True);ap.add_argument("--chrome",required=True);ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    if not a.base.startswith("http://127.0.0.1:"):raise SystemExit("local rehearsal only")
    result=check(a.base.rstrip("/"),a.chrome);a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n");print(json.dumps(result,indent=2))
