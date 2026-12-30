"""Record the local demo UI as a silent MP4 using an installed Edge browser."""

import argparse
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FPS = 4


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "docs/media/ai-support-demo.mp4")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "examples.video_demo:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("Local demo server exited")
            try:
                with urllib.request.urlopen(url, timeout=1):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Local demo did not start")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
            page.goto(url, wait_until="networkidle")
            page.evaluate("""() => {
              const cursor = document.createElement('div');
              cursor.id = 'record-cursor';
              Object.assign(cursor.style, {position:'fixed',width:'18px',height:'18px',
                border:'3px solid #fff',background:'#167968',borderRadius:'50%',
                boxShadow:'0 1px 5px #142b3680',zIndex:9999,pointerEvents:'none',
                left:'-30px',top:'-30px'});
              document.body.append(cursor);
              document.addEventListener('mousemove', e => {
                cursor.style.left=(e.clientX-9)+'px';cursor.style.top=(e.clientY-9)+'px';
              });
            }""")
            encoder = subprocess.Popen([
                imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                "-f", "image2pipe", "-framerate", str(FPS), "-vcodec", "png", "-i", "-",
                "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "23",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(args.output.resolve()),
            ], stdin=subprocess.PIPE)
            try:
                def capture(seconds):
                    deadline = time.monotonic()
                    for _ in range(seconds * FPS):
                        encoder.stdin.write(page.screenshot(type="png"))
                        deadline += 1 / FPS
                        time.sleep(max(0, deadline - time.monotonic()))

                capture(8)
                for button, seconds in [("question", 14), ("book", 13), ("handoff", 12), ("reply", 13)]:
                    page.locator(f"#{button}").hover()
                    page.locator(f"#{button}").click()
                    page.wait_for_load_state("networkidle")
                    capture(seconds)
            finally:
                encoder.stdin.close()
                if encoder.wait() != 0:
                    raise RuntimeError("Video encoding failed")
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
