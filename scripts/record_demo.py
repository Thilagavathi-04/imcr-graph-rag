"""Record a slow, voiceover-friendly <= 3 minute live browser demo video of the ICMR Knowledge Graph Q&A UI."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parents[1]
OUT_MP4 = ROOT_DIR / "docs" / "icmr_graph_qa_demo.mp4"


def record_demo(url: str = "http://localhost:5173", output_mp4: Path = OUT_MP4) -> Path:
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="icmr_demo_"))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                record_video_dir=str(tmp_dir),
                record_video_size={"width": 1280, "height": 800},
                device_scale_factor=1,
            )
            page = context.new_page()

            # 1. Assistant landing screen (~8s)
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(8000)

            # 2. Ask STEMI starter question (~25s total)
            page.locator("button.suggestion", has_text="STEMI").click()
            page.locator(".answer-guideline").first.wait_for(state="visible", timeout=20000)
            page.wait_for_timeout(9000)

            # Highlight Source [1] via inline citation button
            cite_btn = page.locator("button.cite-ref").first
            if cite_btn.count() > 0:
                cite_btn.click()
                page.wait_for_timeout(4000)

            # Expand Graph path used disclosure and scroll slowly
            disclosure = page.locator("button.disclosure").first
            if disclosure.count() > 0:
                disclosure.click()
                page.wait_for_timeout(1200)
                page.locator(".thread").evaluate("el => el.scrollBy({top: 380, behavior: 'smooth'})")
                page.wait_for_timeout(9500)

            # 3. Ask COPD management & drug query (~20s total)
            composer = page.locator(".composer textarea")
            composer.click()
            composer.type("How is COPD managed and what drugs are recommended?", delay=55)
            page.wait_for_timeout(800)
            page.locator("button.send-btn").click()
            page.wait_for_timeout(7500)
            page.locator(".thread").evaluate("el => el.scrollTo({top: el.scrollHeight, behavior: 'smooth'})")
            page.wait_for_timeout(7500)

            # 4. Out-of-scope adversarial refusal query (~16s total)
            composer.click()
            composer.type("How should Ebola hemorrhagic fever be treated with ZMapp?", delay=55)
            page.wait_for_timeout(800)
            page.locator("button.send-btn").click()
            page.locator(".refusal").first.wait_for(state="visible", timeout=15000)
            page.locator(".thread").evaluate("el => el.scrollTo({top: el.scrollHeight, behavior: 'smooth'})")
            page.wait_for_timeout(10500)

            # 5. Knowledge Graph section + live version rollback & restore (~42s total)
            page.locator("button.nav-item", has_text="Knowledge Graph").click()
            page.locator(".bar-list").first.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(9000)

            switch_v10 = page.locator("button.switch-btn", has_text="Switch to v1.0")
            if switch_v10.count() > 0:
                switch_v10.click()
                page.locator(".ok-notice").wait_for(state="visible", timeout=30000)
                page.wait_for_timeout(7500)

                switch_v11 = page.locator("button.switch-btn", has_text="Switch to v1.1")
                if switch_v11.count() > 0:
                    switch_v11.click()
                    page.locator(".ok-notice").wait_for(state="visible", timeout=30000)
                    page.wait_for_timeout(6500)

            # 6. Evaluation section (~17s total)
            page.locator("button.nav-item", has_text="Evaluation").click()
            page.locator(".table").first.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(9000)
            page.locator(".page-body").evaluate("el => el.scrollBy({top: 420, behavior: 'smooth'})")
            page.wait_for_timeout(7500)

            # 7. Pipelines section (~13s total)
            page.locator("button.nav-item", has_text="Pipelines").click()
            page.locator(".pipeline-grid").wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(13000)

            # 8. Audit Logs section (~24s total)
            page.locator("button.nav-item", has_text="Audit Logs").click()
            page.locator(".table").first.wait_for(state="visible", timeout=10000)
            page.wait_for_timeout(8000)
            page.locator(".segmented button", has_text="Refusals").click()
            page.wait_for_timeout(5000)
            page.locator(".segmented button", has_text="Version Switches").click()
            page.wait_for_timeout(5000)
            page.locator(".segmented button", has_text="All").click()
            page.wait_for_timeout(5500)

            video_path = Path(page.video.path())
            context.close()
            browser.close()

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-preset",
                "fast",
                "-crf",
                "23",
                "-movflags",
                "+faststart",
                str(output_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(f"[Demo] Saved MP4 demo video -> {output_mp4} ({output_mp4.stat().st_size / 1024 / 1024:.2f} MB)")
        return output_mp4
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    record_demo()
