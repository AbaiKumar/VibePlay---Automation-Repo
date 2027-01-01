#!/usr/bin/env python3
"""Keeps the APK in this repository as a zip file that needs a password (AES-256).

    pip install pyzipper==0.4.0
    python scripts/protect_apk.py encrypt "the password"      # apk/*.apk -> apk/app.zip
    python scripts/protect_apk.py decrypt "the password"      # apk/app.zip -> apk/*.apk

Without a password on the command line it asks for one, which keeps it out of the shell's history.
On GitHub, "decrypt" takes it from the form of "Run workflow", or else from the secret APK_PASSWORD.
Nobody can recover a forgotten password: make the zip file again from the APK.
"""
import argparse
import getpass
import json
import os
import sys
import zipfile
import zlib
from pathlib import Path

try:
    import pyzipper
except ImportError:
    sys.exit("This needs pyzipper: pip install pyzipper==0.4.0")

FOLDER = Path(__file__).resolve().parent.parent / "apk"
ARCHIVE = FOLDER / "app.zip"
# Anyone who can download the zip file can try passwords on it, without a limit.
MIN_LENGTH = 16


def github_password():
    """The password typed in "Run workflow", else the repository's secret."""
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    password = (event.get("inputs") or {}).get("apk_password") or os.environ.get("APK_PASSWORD") or ""
    if not password:
        sys.exit("No password. Type it in \"Run workflow\", or for pull requests add the repository secret APK_PASSWORD.")
    # GitHub reads this line, does not show it, and hides the password in the rest of the job's log.
    print("::add-mask::" + password.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"), flush=True)
    return password


def encrypt(password):
    if len(password) < MIN_LENGTH or password != password.strip():
        sys.exit(f"Use a password of at least {MIN_LENGTH} characters, without spaces at its ends.")
    apks = sorted(FOLDER.glob("*.apk"))
    if len(apks) != 1:
        sys.exit(f"Expected exactly one APK in {FOLDER}, found {len(apks)}.")
    apk = apks[0]
    # An earlier zip file is replaced only when the new one is complete and opens.
    draft = ARCHIVE.with_suffix(".tmp")
    try:
        with pyzipper.AESZipFile(draft, "w", compression=zipfile.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as archive:
            archive.setpassword(password.encode("utf-8"))
            archive.write(apk, apk.name)
        if read(draft, password) != (apk.name, apk.read_bytes()):
            sys.exit("The zip file does not match the APK. Nothing was changed.")
        draft.replace(ARCHIVE)
    finally:
        draft.unlink(missing_ok=True)
    print(f"Made {ARCHIVE} from {apk.name}. Commit the zip file, not the APK.")


def read(path, password):
    """The name and content of the APK in the zip file."""
    try:
        with pyzipper.AESZipFile(path) as archive:
            entries = archive.infolist()
            # The name decides where the file is written, so it must be a plain one.
            if len(entries) != 1 or not entries[0].filename.endswith(".apk") or set(entries[0].filename) & set("/\\:"):
                sys.exit(f"{path.name} must hold one APK and nothing else.")
            if not entries[0].flag_bits & 1:
                sys.exit(f"{path.name} is not protected by a password. Make it with this script.")
            archive.setpassword(password.encode("utf-8"))
            return entries[0].filename, archive.read(entries[0])
    except (RuntimeError, zipfile.BadZipFile, pyzipper.BadZipFile, zlib.error):
        sys.exit(f"Wrong password, or {path.name} is damaged.")


def decrypt(password):
    if not ARCHIVE.is_file():
        sys.exit(f"{ARCHIVE} is missing. Make it with: python scripts/protect_apk.py encrypt")
    name, content = read(ARCHIVE, password)
    (FOLDER / name).write_bytes(content)
    print(f"Unlocked {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["encrypt", "decrypt"])
    parser.add_argument("password", nargs="?", help="asked for when left out")
    args = parser.parse_args()
    password = args.password
    if password is None and args.action == "decrypt" and os.environ.get("GITHUB_ACTIONS") == "true":
        password = github_password()
    elif password is None:
        password = getpass.getpass("Password: ")
        if args.action == "encrypt" and getpass.getpass("Again: ") != password:
            sys.exit("The two passwords differ.")
    {"encrypt": encrypt, "decrypt": decrypt}[args.action](password)


if __name__ == "__main__":
    main()
