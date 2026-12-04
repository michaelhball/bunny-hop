#!/usr/bin/env python3
"""Build a Play upload bundle on this Mac with the dedicated upload key."""
import argparse
import hmac
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile


ANDROID = Path(__file__).resolve().parents[1]
OUTPUTS = ANDROID / "app/build/outputs"
STORE = Path.home() / "Library/Application Support/bunnyhop-release/play-upload.p12"
SERVICE = "dev.bunnyhop.play-upload"
ALIAS = "upload"
SECURITY = "/usr/bin/security"
PACKAGE = "com.agiantbunny.hop"


def password():
    result = subprocess.run([SECURITY, "find-generic-password", "-s", SERVICE, "-a", ALIAS, "-w"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.returncode or not result.stdout.strip():
        raise SystemExit("Could not read the bunnyhop upload password from the Mac Keychain.")
    return result.stdout.rstrip(b"\n")


def key_command(args, secret):
    # JDK reads this pipe directly. Neither Gradle nor the command line receives the password.
    subprocess.run([*args, "-storepass:file", "/dev/stdin"], input=secret + b"\n", check=True)


def verify(bundle, secret):
    key_command(["jarsigner", "-verify", "-strict", "-keystore", str(STORE), "-storetype", "PKCS12",
                 str(bundle), ALIAS], secret)


def init_key():
    STORE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lookup = subprocess.run([SECURITY, "find-generic-password", "-s", SERVICE, "-a", ALIAS],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if STORE.exists() or lookup.returncode != 44:  # errSecItemNotFound
        raise SystemExit("An upload key or Keychain entry already exists, or Keychain is unavailable. Use the existing key or restore it.")
    secret = secrets.token_hex(32).encode("ascii")
    with tempfile.TemporaryDirectory(dir=STORE.parent) as temp:
        new_store = Path(temp) / STORE.name
        key_command(["keytool", "-genkeypair", "-noprompt", "-keystore", str(new_store),
                     "-storetype", "PKCS12", "-alias", ALIAS, "-keyalg", "RSA", "-keysize", "4096",
                     "-sigalg", "SHA256withRSA", "-validity", "10000", "-dname", "CN=bunnyhop upload"], secret)
        new_store.chmod(0o600)
        # security's interactive mode accepts the command on stdin. The generated hex
        # contains no command syntax. Omit -U so an existing item cannot be replaced.
        command = f"add-generic-password -s {SERVICE} -a {ALIAS} -w ".encode() + secret + b"\n"
        subprocess.run([SECURITY, "-i"], input=command, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True)
        if not hmac.compare_digest(password(), secret):
            raise SystemExit("Keychain did not store the new upload password.")
        os.link(new_store, STORE)  # Atomic, and cannot overwrite a pre-existing key.
    print(f"Upload key saved to {STORE}. Its password is in Keychain under {SERVICE}.")


def build(directory):
    if not STORE.is_file():
        raise SystemExit(f"Missing upload key at {STORE}. For a new Play app, run init-key once.")
    env = os.environ.copy()
    sdk = Path.home() / "Library/Android/sdk"
    if sdk.is_dir() and not env.get("ANDROID_SDK_ROOT"):
        env.setdefault("ANDROID_HOME", str(sdk))
    subprocess.run(["./gradlew", "--no-daemon", ":app:bundleRelease", ":app:assembleRelease"], cwd=ANDROID,
                   env=env, check=True)
    metadata = json.loads((OUTPUTS / "apk/release/output-metadata.json").read_text())
    if metadata["applicationId"] != PACKAGE or metadata["variantName"] != "release":
        raise SystemExit("Unexpected Android release metadata.")
    version = metadata["elements"][0]["versionName"]
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"bunnyhop-{version}.aab"
    secret = password()
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        signed = Path(temp) / "signed.aab"
        keystore = ["-keystore", str(STORE), "-storetype", "PKCS12"]
        key_command(["jarsigner", *keystore, "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
                     "-signedjar", str(signed), str(OUTPUTS / "bundle/release/app-release.aab"), ALIAS], secret)
        verify(signed, secret)
        signed.replace(target)
    print(target)


def publish_internal(bundle, credentials):
    publisher = shutil.which("fastlane")
    if not publisher:
        raise SystemExit("Install fastlane on the release Mac to publish via the Play API.")
    if not bundle.is_file() or not credentials.is_file():
        raise SystemExit("Supply the signed AAB and a Play credentials file for this app.")
    verify(bundle, password())
    # Use an empty working directory and explicit Supply options so another app's
    # Fastfile, metadata, or promotion settings cannot affect this release.
    env = {key: value for key, value in os.environ.items() if not key.startswith("SUPPLY_")}
    env.update(FASTLANE_SKIP_UPDATE_CHECK="1", FASTLANE_OPT_OUT_USAGE="1", CI="true")
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([publisher, "supply", "--package_name", PACKAGE, "--track", "internal",
                        "--release_status", "completed", "--json_key", str(credentials), "--aab", str(bundle),
                        "--skip_upload_apk", "true", "--skip_upload_metadata", "true", "--skip_upload_images",
                        "true", "--skip_upload_screenshots", "true", "--skip_upload_changelogs", "true"],
                       cwd=work, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-key", help="Create the dedicated upload key once, before the first Play release")
    bundle = commands.add_parser("build", help="Build and verify a signed Android App Bundle")
    bundle.add_argument("--out-dir", type=Path, default=OUTPUTS / "play")
    upload = commands.add_parser("publish-internal", help="Publish a signed update to the internal track")
    upload.add_argument("aab", type=Path)
    upload.add_argument("--credentials", type=Path, required=True, help="App-scoped Google Play credentials file")
    options = parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "The signing key for this workflow is in the macOS Keychain.\n")
    if options.command == "init-key":
        init_key()
    elif options.command == "build":
        build(options.out_dir.expanduser().resolve())
    else:
        publish_internal(options.aab.expanduser().resolve(), options.credentials.expanduser().resolve())
