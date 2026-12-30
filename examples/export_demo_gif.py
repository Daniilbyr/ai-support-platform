"""Export the silent demo as a looping README animation."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "docs/media"


def main():
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    filters = "fps=15,scale=960:-1:flags=lanczos"
    with TemporaryDirectory() as directory:
        palette = str(Path(directory) / "palette.png")
        source = str(MEDIA / "ai-support-demo.mp4")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", source, "-vf",
                        filters + ",palettegen=max_colors=128:stats_mode=diff",
                        "-frames:v", "1", palette], check=True)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", source, "-i", palette,
                        "-lavfi", filters + "[v];[v][1:v]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
                        "-loop", "0", str(MEDIA / "ai-support-demo.gif")], check=True)


if __name__ == "__main__":
    main()
