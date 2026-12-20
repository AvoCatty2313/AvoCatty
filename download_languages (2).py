"""Download official Tesseract tessdata_fast language packs for portable builds."""
from pathlib import Path
from urllib.request import Request, urlopen

LANGUAGES = ("ukr", "rus", "eng")
BASE_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"
DEST = Path(__file__).resolve().parent / "tessdata"


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    for language in LANGUAGES:
        target = DEST / f"{language}.traineddata"
        if target.exists() and target.stat().st_size > 100_000:
            print(f"[OK] {language}: already present")
            continue
        request = Request(BASE_URL + target.name, headers={"User-Agent": "DocumentControlCenter-AvoCatty"})
        print(f"Downloading {language} language data...")
        with urlopen(request, timeout=90) as response:
            data = response.read()
        if len(data) < 100_000:
            raise RuntimeError(f"Downloaded language file looks incomplete: {language}")
        target.write_bytes(data)
        print(f"[OK] {language}: {len(data):,} bytes")
    print(f"Language data ready: {DEST}")


if __name__ == "__main__":
    main()
