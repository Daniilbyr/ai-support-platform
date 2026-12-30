"""Record a smooth, silent local workflow using Edge's browser screencast."""

import argparse
import base64
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FPS = 24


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
            page.goto(url, wait_until="load")
            page.evaluate("""() => {
              const cursor = document.createElement('div');
              cursor.id = 'record-cursor';
              cursor.innerHTML = '<svg width="22" height="27" viewBox="0 0 22 27"><path d="M3 2 L3 21 L8 16 L12 25 L16 23 L12 14 L20 14 Z" fill="#25382f" stroke="white" stroke-width="1.8" stroke-linejoin="round"/></svg>';
              Object.assign(cursor.style, {position:'fixed',left:'-40px',top:'-40px',
                zIndex:9999,pointerEvents:'none',filter:'drop-shadow(0 2px 3px #24332f55)'});
              document.body.append(cursor);
              document.addEventListener('mousemove', e => {
                cursor.style.left=e.clientX+'px';cursor.style.top=e.clientY+'px';
              });
            }""")
            encoder = subprocess.Popen([
                imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                "-f", "image2pipe", "-framerate", str(FPS), "-vcodec", "mjpeg", "-i", "-",
                "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "22",
                "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-color_range", "tv",
                "-movflags", "+faststart", str(args.output.resolve()),
            ], stdin=subprocess.PIPE)
            cdp = page.context.new_cdp_session(page)
            frame = page.screenshot(type="jpeg", quality=90)
            started = time.monotonic()
            written = 0

            def flush_frames():
                nonlocal written
                target = int((time.monotonic() - started) * FPS)
                while written < target:
                    encoder.stdin.write(frame)
                    written += 1

            def on_frame(event):
                nonlocal frame
                flush_frames()
                frame = base64.b64decode(event["data"])
                cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

            cdp.on("Page.screencastFrame", on_frame)
            page.mouse.move(1100, 730)
            cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 90,
                                            "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1})
            x, y = 1100.0, 730.0

            def move_to(locator):
                nonlocal x, y
                box = locator.bounding_box()
                if not box:
                    raise RuntimeError("Target is not visible")
                tx, ty = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                sx, sy = x, y
                for i in range(1, 19):
                    t = i / 18
                    ease = t * t * (3 - 2 * t)
                    page.mouse.move(sx + (tx - sx) * ease, sy + (ty - sy) * ease)
                    page.wait_for_timeout(12)
                x, y = tx, ty

            def click(selector):
                move_to(page.locator(selector))
                page.mouse.down()
                page.wait_for_timeout(65)
                page.mouse.up()

            try:
                page.wait_for_timeout(1000)
                click("#question")
                page.keyboard.type("Здравствуйте! Подскажите часы работы студии.", delay=32)
                page.keyboard.press("Enter")
                page.locator(".source").wait_for()
                page.wait_for_timeout(2600)
                click("#bookButton")
                page.locator("#bookingDialog").wait_for(state="visible")
                page.wait_for_timeout(900)
                click("#confirmBooking")
                page.locator("#bookingDialog").wait_for(state="hidden")
                page.wait_for_timeout(2200)
                click("#handoffButton")
                page.locator("#operatorForm").wait_for(state="visible")
                page.wait_for_timeout(1800)
                click("#reply")
                page.keyboard.type("Здравствуйте! Вижу вашу запись. До встречи!", delay=32)
                click("#operatorForm button")
                page.locator(".bubble").last.wait_for()
                page.wait_for_timeout(3000)
                flush_frames()
            finally:
                cdp.send("Page.stopScreencast")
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
