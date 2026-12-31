"""Build the upload archive without local settings or dependencies."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
FILES = ("index.py", "app.py", "store.py", "knowledge.json", "requirements.txt")


def main():
    target = ROOT / "ai-support-function.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
    print(target)


if __name__ == "__main__":
    main()
