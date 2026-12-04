"""Publish a verified, tagged bunnyhop bundle to the one internal testing track."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

ANDROID = Path(__file__).resolve().parents[1]
PACKAGE = "com.agiantbunny.hop"
API = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{PACKAGE}/edits"
UPLOAD = f"https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/{PACKAGE}/edits"


def metadata(tag):
    config = (ANDROID / "app/build.gradle").read_text()
    version = re.search(r"versionName '([^']+)'", config)[1]
    code = int(re.search(r"versionCode (\d+)", config)[1])
    if not re.fullmatch(r"0\.0\.[0-9]+", version) or tag != "android-v" + version:
        raise ValueError(f"Android release tag must match android-v{version}.")
    notes = (ANDROID / "play/notes" / f"{version}.txt").read_text(encoding="utf-8").strip()
    if not 1 <= len(notes) <= 500:
        raise ValueError("Provide 1 to 500 characters of tester-facing release notes.")
    return version, code, notes


def request(method, url, data=None):
    raw = isinstance(data, bytes)
    payload = data if raw else (json.dumps(data).encode() if data is not None else None)
    headers = {"Authorization": "Bearer " + os.environ["PLAY_ACCESS_TOKEN"],
               "Content-Type": "application/octet-stream" if raw else "application/json"}
    req = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=180) as reply:
            body = reply.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read()).get("error", {}).get("message", str(error))
        raise RuntimeError(f"Play returned HTTP {error.code}. {detail}") from None


def publish(tag, bundle, api=request):
    version, code, notes = metadata(tag)
    edit = api("POST", API, {})["id"]
    url = f"{API}/{edit}"
    committed = False
    try:
        track = api("GET", url + "/tracks/internal")
        releases = track.get("releases", [])
        for release in releases:
            codes = list(map(int, release.get("versionCodes", [])))
            if any(previous > code for previous in codes):
                raise ValueError("A newer Android version is already on internal testing.")
            if code in codes and release.get("status") == "completed":
                if {"language": "en-US", "text": notes} not in release.get("releaseNotes", []):
                    raise ValueError("This version already exists with different release notes.")
                print(f"{tag} is already available on internal testing.")
                return
        data = bundle.read_bytes()
        reply = api("POST", f"{UPLOAD}/{edit}/bundles?uploadType=media", data)
        if int(reply["versionCode"]) != code or reply["sha256"].lower() != hashlib.sha256(data).hexdigest():
            raise ValueError("Google Play received an unexpected bundle version or checksum.")
        release = {"name": version, "versionCodes": [str(code)], "status": "completed",
                   "releaseNotes": [{"language": "en-US", "text": notes}]}
        api("PUT", url + "/tracks/internal", {"track": "internal", "releases": [release]})
        api("POST", url + ":validate", {})
        api("POST", url + ":commit", {})
        committed = True
        print(f"Published {tag} ({code}) to internal testing.\n{notes}")
    finally:
        if not committed:
            try:
                api("DELETE", url)
            except RuntimeError as error:
                print(f"Couldn’t discard temporary Play edit. {error}", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    if args.bundle:
        publish(args.tag, args.bundle)
    else:
        version, code, notes = metadata(args.tag)
        print(f"Android {version} ({code})\n{notes}")
