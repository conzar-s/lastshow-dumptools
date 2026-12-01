import os
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse, quote
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

BASE_URL = "https://cdn.lastshow.gg"
XML_FILE = "assets.xml"
OUTPUT_DIR = Path("cdndump")
WORKERS = 12
FETCH_REMAINING_PAGES = True
LISTING_URL = BASE_URL + "/"

OUTPUT_DIR.mkdir(exist_ok=True)

def parse_listing(xml_data):
    root = ET.fromstring(xml_data)
    keys = []

    for contents in root.findall(".//{*}Contents"):
        key = contents.find("{*}Key")

        if key is not None and key.text:
            keys.append(key.text.strip())

    truncated = root.findtext(".//{*}IsTruncated", "false")
    marker = root.findtext(".//{*}NextMarker")

    return keys, truncated.lower() == "true", marker


def load_all_keys():
    print("[XML] Reading bucket listing...")

    with open(XML_FILE, "rb") as f:
        xml_data = f.read()

    keys, truncated, marker = parse_listing(xml_data)

    print(f"[XML] Found {len(keys)} assets.")
    while truncated and FETCH_REMAINING_PAGES and marker:
        print(f"[XML] Fetching next page after {marker}")

        try:
            response = requests.get(
                LISTING_URL,
                params={"marker": marker},
                timeout=30
            )
            response.raise_for_status()

            new_keys, truncated, marker = parse_listing(
                response.content
            )

            keys.extend(new_keys)
            print(f"[XML] Total assets: {len(keys)}")

        except requests.RequestException as e:
            print(f"[XML] Pagination unavailable: {e}")
            print("[XML] Continuing with assets already found.")
            break

    return list(dict.fromkeys(keys))


def download(key):
    relative = Path(key)

    if relative.is_absolute() or ".." in relative.parts:
        return False, f"UNSAFE: {key}"

    destination = OUTPUT_DIR / relative

    if destination.exists():
        return True, f"SKIP: {key}"

    destination.parent.mkdir(parents=True, exist_ok=True)

    url = BASE_URL.rstrip("/") + "/" + quote(key, safe="/")

    try:
        response = requests.get(url, timeout=60, stream=True)
        response.raise_for_status()

        with open(destination, "wb") as f:
            for chunk in response.iter_content(1024 * 128):
                if chunk:
                    f.write(chunk)

        return True, f"OK: {key}"

    except Exception as e:
        if destination.exists():
            destination.unlink()

        return False, f"FAILED: {key} ({e})"


def main():
    keys = load_all_keys()

    print(f"\n[DOWNLOAD] Starting {len(keys)} downloads")
    print(f"[DOWNLOAD] Destination: {OUTPUT_DIR.resolve()}\n")

    successful = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = {
            executor.submit(download, key): key
            for key in keys
        }

        for i, future in enumerate(as_completed(futures), 1):
            success, message = future.result()

            if success:
                successful += 1
            else:
                failed += 1

            print(f"[{i}/{len(keys)}] {message}")

    print("\nIt's done!")
    print(f"Total:      {len(keys)}")
    print(f"Successful: {successful}")
    print(f"Failed:     {failed}")
    print(f"Location:   {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
