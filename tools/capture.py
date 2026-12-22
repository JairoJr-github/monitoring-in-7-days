"""Screenshots + screen recording of the running stack (used by the screenshots workflow).

  pip install playwright && playwright install chromium
  python tools/capture.py --password change-me --out docs/img
"""
import argparse
import glob
import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

DASHBOARDS = ["host", "containers", "http-uptime", "database", "business"]

ap = argparse.ArgumentParser()
ap.add_argument("--grafana", default="http://localhost:3000")
ap.add_argument("--alertmanager", default="http://localhost:9093")
ap.add_argument("--password", default="admin")
ap.add_argument("--out", default="docs/img")
ap.add_argument("--range", default="30m", help="time window shown in the dashboards")
args = ap.parse_args()
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
vid = Path(tempfile.mkdtemp())

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1,
                              record_video_dir=str(vid), record_video_size={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(f"{args.grafana}/login")
    page.fill("input[name=user]", "admin")
    page.fill("input[name=password]", args.password)
    page.click("button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url, timeout=30000)
    page.wait_for_timeout(1500)
    for uid in DASHBOARDS:
        page.goto(f"{args.grafana}/d/{uid}?orgId=1&kiosk&refresh=5s&from=now-{args.range}&to=now")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(5000)  # panels render, then one live refresh lands in the recording
        page.screenshot(path=str(out / f"{uid}.png"))
    page.goto(f"{args.alertmanager}/#/alerts")
    page.wait_for_timeout(3500)
    page.screenshot(path=str(out / "alertmanager.png"))
    ctx.close()
    browser.close()

webm = glob.glob(str(vid / "*.webm"))[0]
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "4", "-i", webm, "-vf",
                "fps=4,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=48:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                str(out / "demo.gif")], check=True)
shutil.copy(webm, out / "demo.webm")
print("captured", sorted(x.name for x in out.iterdir()))
