"""The one-line installer (install.sh served by the website).

Runs the real script against a fake release folder (file:// URL) with a good
hash, a bad hash and a missing entry. A bad or missing hash must fail and
install nothing. No network, no sudo, nothing outside tmp_path."""

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# Dev tree: the website source; exported tree: the website itself.
CANDIDATES = [ROOT / "scripts" / "public" / "site" / "install.sh", ROOT / "docs" / "install.sh"]
SCRIPT = next((p for p in CANDIDATES if p.exists()), None)
if SCRIPT is None:
    pytest.skip("install.sh not present", allow_module_level=True)

IS_MAC = sys.platform == "darwin" and shutil.which("hdiutil") is not None
DMG = "Sayclick-macOS.dmg"
APPIMAGE = "Sayclick-linux-x86_64.AppImage"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_sums(release: Path, entries: dict[str, str]) -> None:
    (release / "SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n, h in entries.items()), encoding="utf-8")


def msys_path_env(path_value: str) -> str:
    """PATH as Git Bash resolves it. On Windows os.environ carries ';'-separated
    'C:\\...' entries and fakebin is a Windows path: /bin/sh finds no command in
    a backslash entry, so the macOS stubs are skipped and the real git, make and
    curl run instead (observed: the fallback test cloned example.invalid with
    the real git). Convert every entry to the /c/... form, ':' separated."""
    if os.name != "nt":
        return path_value
    # Keep drive letters intact while splitting on both separators.
    parts = re.findall(r"[A-Za-z]:[/\\][^;:]*|[^;:]+", path_value)
    out = []
    for part in parts:
        part = part.replace("\\", "/").strip()
        m = re.match(r"^([A-Za-z]):/(.*)$", part)
        if m:
            part = f"/{m.group(1).lower()}/{m.group(2)}"
        if part:
            out.append(part)
    return ":".join(out)


def run(tmp_path: Path, release: Path, dest: Path, **extra: str) -> subprocess.CompletedProcess:
    tmpdir = tmp_path / "t"
    tmpdir.mkdir(exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin"),
        "HOME": str(tmp_path / "home"),
        "TMPDIR": str(tmpdir),
        "SAYCLICK_RELEASE_URL": release.as_uri(),
        "SAYCLICK_INSTALL_DIR": str(dest),
        "SAYCLICK_NO_OPEN": "1",
        **extra,
    }
    env["PATH"] = msys_path_env(env["PATH"])
    return subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)


def leftovers(tmp_path: Path) -> list[Path]:
    return list((tmp_path / "t").iterdir())


def mounted(tmp_path: Path) -> bool:
    """Is anything still mounted under the script's temp folder? (Checks mount
    points, not `hdiutil info`: macOS may attach a new DMG on its own to scan it.)"""
    table = subprocess.run(["mount"], capture_output=True, text=True).stdout
    t = tmp_path / "t"
    return str(t) in table or str(t.resolve()) in table


@pytest.fixture
def mac_release(tmp_path):
    """A release folder with a real DMG holding a tiny Sayclick.app."""
    if not IS_MAC:
        pytest.skip("needs macOS hdiutil")
    src = tmp_path / "dmgroot"
    app = src / "Sayclick.app" / "Contents"
    (app / "MacOS").mkdir(parents=True)
    (app / "Info.plist").write_bytes(
        plistlib.dumps(
            {"CFBundleIdentifier": "test.sayclick.fake", "CFBundleExecutable": "Sayclick", "CFBundleVersion": "9.9"}
        )
    )
    exe = app / "MacOS" / "Sayclick"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    release = tmp_path / "release"
    release.mkdir()
    subprocess.run(
        [
            "hdiutil",
            "create",
            "-quiet",
            "-srcfolder",
            str(src),
            "-volname",
            "Sayclick",
            "-format",
            "UDZO",
            "-ov",
            str(release / DMG),
        ],
        check=True,
        timeout=120,
    )
    yield release
    detach_images_under(tmp_path)


def detach_images_under(root: Path) -> None:
    """macOS sometimes attaches a freshly made DMG by itself (no mount point)
    to scan it. Detach any image of ours so the test leaves nothing behind."""
    out = subprocess.run(["hdiutil", "info", "-plist"], capture_output=True, timeout=30).stdout
    try:
        images = plistlib.loads(out).get("images", [])
    except Exception:
        return
    prefixes = (str(root), str(root.resolve()))
    for image in images:
        if str(image.get("image-path", "")).startswith(prefixes):
            devs = [e["dev-entry"] for e in image.get("system-entities", []) if "dev-entry" in e]
            if devs:
                subprocess.run(
                    ["hdiutil", "detach", "-force", "-quiet", min(devs, key=len)], capture_output=True, timeout=30
                )


@pytest.fixture
def linux_release(tmp_path):
    release = tmp_path / "release"
    release.mkdir()
    (release / APPIMAGE).write_bytes(b"\x7fELF fake appimage\n")
    return release


def test_shellcheck_clean():
    sc = shutil.which("shellcheck")
    if not sc:
        pytest.skip("shellcheck not installed")
    r = subprocess.run([sc, "-s", "sh", str(SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_script_runs_only_from_its_last_line():
    """A download cut short must run nothing: all work happens in main, called last."""
    lines = [ln for ln in SCRIPT.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines[-1] == 'main "$@"'
    assert not [ln for ln in lines if "sudo" in ln.split("#")[0]]


def test_good_hash_installs_the_app(tmp_path, mac_release):
    write_sums(mac_release, {DMG: sha256(mac_release / DMG)})
    dest = tmp_path / "Apps"
    r = run(tmp_path, mac_release, dest)
    assert r.returncode == 0, r.stdout + r.stderr
    plist = dest / "Sayclick.app" / "Contents" / "Info.plist"
    assert plistlib.loads(plist.read_bytes())["CFBundleVersion"] == "9.9"
    assert os.access(dest / "Sayclick.app" / "Contents" / "MacOS" / "Sayclick", os.X_OK)
    assert "Checksum OK" in r.stdout
    assert not (dest / ".Sayclick.app.installing").exists()
    assert not mounted(tmp_path) and not leftovers(tmp_path)


def test_good_hash_replaces_an_older_install(tmp_path, mac_release):
    write_sums(mac_release, {DMG: sha256(mac_release / DMG).upper()})  # case of the hex does not matter
    dest = tmp_path / "Apps"
    (dest / "Sayclick.app" / "old").mkdir(parents=True)
    r = run(tmp_path, mac_release, dest)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (dest / "Sayclick.app" / "old").exists()
    assert (dest / "Sayclick.app" / "Contents" / "Info.plist").exists()


@pytest.mark.parametrize("sums", ["bad", "missing", "malformed"])
def test_bad_or_missing_hash_installs_nothing(tmp_path, mac_release, sums):
    good = sha256(mac_release / DMG)
    if sums == "bad":
        write_sums(mac_release, {DMG: good[:-1] + ("0" if good[-1] != "0" else "1")})
    elif sums == "missing":
        write_sums(mac_release, {"Sayclick-other.dmg": good})
    else:
        write_sums(mac_release, {DMG: good[:40]})
    dest = tmp_path / "Apps"
    r = run(tmp_path, mac_release, dest)
    assert r.returncode != 0
    assert "nothing was installed" in r.stderr
    assert not dest.exists() or not any(dest.iterdir())
    assert not mounted(tmp_path) and not leftovers(tmp_path)


def test_bad_hash_keeps_the_existing_install(tmp_path, mac_release):
    write_sums(mac_release, {DMG: "0" * 64})
    dest = tmp_path / "Apps"
    keep = dest / "Sayclick.app" / "keep"
    keep.mkdir(parents=True)
    r = run(tmp_path, mac_release, dest)
    assert r.returncode != 0 and "checksum mismatch" in r.stderr
    assert keep.exists() and sorted(p.name for p in dest.iterdir()) == ["Sayclick.app"]


def test_missing_release_fails(tmp_path):
    release = tmp_path / "empty"
    release.mkdir()
    dest = tmp_path / "Apps"
    r = run(tmp_path, release, dest, SAYCLICK_OS="Linux", SAYCLICK_ARCH="x86_64")
    assert r.returncode != 0 and "could not download" in r.stderr
    assert not dest.exists()


def stub_mac_tools(tmp_path: Path) -> Path:
    """Fake sw_vers/hdiutil/xcode-select/git/make so the macOS path runs anywhere.

    The git stub creates the clone destination; the make stub creates a tiny
    app/build/Sayclick.app inside it, like a real `make app` would."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir(exist_ok=True)
    stubs = {
        "sw_vers": "#!/bin/sh\necho 14.0\n",
        "hdiutil": "#!/bin/sh\nexit 0\n",
        "xcode-select": "#!/bin/sh\necho /Library/Developer/CommandLineTools\n",
        "git": '#!/bin/sh\nfor last; do :; done\nmkdir -p "$last/.git"\n',
        "make": "#!/bin/sh\nmkdir -p app/build/Sayclick.app/Contents\ntouch app/build/Sayclick.app/Contents/built-from-source\n",
    }
    for name, body in stubs.items():
        p = fakebin / name
        p.write_text(body, encoding="utf-8")
        p.chmod(0o755)
    return fakebin


def test_missing_release_falls_back_to_source_build_on_macos(tmp_path):
    release = tmp_path / "empty"
    release.mkdir()
    dest = tmp_path / "Apps"
    fakebin = stub_mac_tools(tmp_path)
    r = run(
        tmp_path,
        release,
        dest,
        SAYCLICK_OS="Darwin",
        PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        SAYCLICK_SOURCE_DIR=str(tmp_path / "src"),
        SAYCLICK_REPO_URL="https://example.invalid/sayclick",
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_script_runs_only_from_its_last_line():
    """A download cut short must run nothing: all work happens in main, called last."""
    lines = [ln for ln in SCRIPT.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines[-1] == 'main "$@"'
    assert not [ln for ln in lines if "sudo" in ln.split("#")[0]]


def test_good_hash_installs_the_app(tmp_path, mac_release):
    write_sums(mac_release, {DMG: sha256(mac_release / DMG)})
    dest = tmp_path / "Apps"
    r = run(tmp_path, mac_release, dest)
    assert r.returncode == 0, r.stdout + r.stderr
    plist = dest / "Sayclick.app" / "Contents" / "Info.plist"
    assert plistlib.loads(plist.read_bytes())["CFBundleVersion"] == "9.9"
    assert os.access(dest / "Sayclick.app" / "Contents" / "MacOS" / "Sayclick", os.X_OK)
    assert "Checksum OK" in r.stdout
    assert not (dest / ".Sayclick.app.installing").exists()
    assert not mounted(tmp_path) and not leftovers(tmp_path)


def test_good_hash_replaces_an_older_install(tmp_path, mac_release):
    write_sums(mac_release, {DMG: sha256(mac_release / DMG).upper()})  # case of the hex does not matter
    dest = tmp_path / "Apps"
    (dest / "Sayclick.app" / "old").mkdir(parents=True)
    r = run(tmp_path, mac_release, dest)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (dest / "Sayclick.app" / "old").exists()
    assert (dest / "Sayclick.app" / "Contents" / "Info.plist").exists()


@pytest.mark.parametrize("sums", ["bad", "missing", "malformed"])
def test_bad_or_missing_hash_installs_nothing(tmp_path, mac_release, sums):
    good = sha256(mac_release / DMG)
    if sums == "bad":
        write_sums(mac_release, {DMG: good[:-1] + ("0" if good[-1] != "0" else "1")})
    elif sums == "missing":
        write_sums(mac_release, {"Sayclick-other.dmg": good})
    else:
        write_sums(mac_release, {DMG: good[:40]})
    dest = tmp_path / "Apps"
    r = run(tmp_path, mac_release, dest)
    assert r.returncode != 0
    assert "nothing was installed" in r.stderr
    assert not dest.exists() or not any(dest.iterdir())
    assert not mounted(tmp_path) and not leftovers(tmp_path)


def test_bad_hash_keeps_the_existing_install(tmp_path, mac_release):
    write_sums(mac_release, {DMG: "0" * 64})
    dest = tmp_path / "Apps"
    keep = dest / "Sayclick.app" / "keep"
    keep.mkdir(parents=True)
    r = run(tmp_path, mac_release, dest)
    assert r.returncode != 0 and "checksum mismatch" in r.stderr
    assert keep.exists() and sorted(p.name for p in dest.iterdir()) == ["Sayclick.app"]


def test_missing_release_fails(tmp_path):
    release = tmp_path / "empty"
    release.mkdir()
    dest = tmp_path / "Apps"
    r = run(tmp_path, release, dest, SAYCLICK_OS="Linux", SAYCLICK_ARCH="x86_64")
    assert r.returncode != 0 and "could not download" in r.stderr
    assert not dest.exists()


def stub_mac_tools(tmp_path: Path) -> Path:
    """Fake sw_vers/hdiutil/xcode-select/git/make so the macOS path runs anywhere.

    The git stub creates the clone destination; the make stub creates a tiny
    app/build/Sayclick.app inside it, like a real `make app` would."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir(exist_ok=True)
    stubs = {
        "sw_vers": "#!/bin/sh\necho 14.0\n",
        "hdiutil": "#!/bin/sh\nexit 0\n",
        "xcode-select": "#!/bin/sh\necho /Library/Developer/CommandLineTools\n",
        "git": '#!/bin/sh\nfor last; do :; done\nmkdir -p "$last/.git"\n',
        "make": "#!/bin/sh\nmkdir -p app/build/Sayclick.app/Contents\ntouch app/build/Sayclick.app/Contents/built-from-source\n",
    }
    for name, body in stubs.items():
        p = fakebin / name
        p.write_text(body, encoding="utf-8")
        p.chmod(0o755)
    return fakebin


def test_missing_release_falls_back_to_source_build_on_macos(tmp_path):
    release = tmp_path / "empty"
    release.mkdir()
    dest = tmp_path / "Apps"
    fakebin = stub_mac_tools(tmp_path)
    r = run(
        tmp_path,
        release,
        dest,
        SAYCLICK_OS="Darwin",
        PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        SAYCLICK_SOURCE_DIR=str(tmp_path / "src"),
        SAYCLICK_REPO_URL="https://example.invalid/sayclick",
    )
    if os.name == "nt":  # TEMPORARY diagnostic, removed once the stub lookup is understood
        composed = f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
        converted = msys_path_env(composed)
        print("DBG converted PATH[:400]:", converted[:400])
        probe = subprocess.run(
            ["sh", "-c", "command -v git; git --version 2>&1 | head -1"],
            env={"PATH": converted, "SystemRoot": os.environ.get("SystemRoot", ""), "HOME": str(tmp_path / "home")},
            capture_output=True, text=True, timeout=60,
        )
        print("DBG probe(converted env):", probe.stdout[:300], "|", probe.stderr[:200])
    r = run(
        tmp_path,
        release,
        dest,
        SAYCLICK_OS="Darwin",
        PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        SAYCLICK_SOURCE_DIR=str(tmp_path / "src"),
        SAYCLICK_REPO_URL="https://example.invalid/sayclick",
    )
    if os.name == "nt":  # TEMPORARY diagnostic
        print("DBG stdout:", r.stdout[:600])
        print("DBG stderr:", r.stderr[:600])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "building Sayclick from source" in r.stdout
    assert (dest / "Sayclick.app" / "Contents" / "built-from-source").exists()
    assert not leftovers(tmp_path)


def test_checksum_mismatch_never_falls_back_to_source(tmp_path):
    release = tmp_path / "release"
    release.mkdir()
    (release / DMG).write_bytes(b"not a real dmg\n")
    write_sums(release, {DMG: "0" * 64})
    dest = tmp_path / "Apps"
    fakebin = stub_mac_tools(tmp_path)
    r = run(
        tmp_path,
        release,
        dest,
        SAYCLICK_OS="Darwin",
        PATH=f"{fakebin}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        SAYCLICK_SOURCE_DIR=str(tmp_path / "src"),
    )
    assert r.returncode != 0 and "checksum mismatch" in r.stderr
    assert not (tmp_path / "src").exists()
    assert not dest.exists() or not any(dest.iterdir())


def test_source_build_bootstraps_uv_when_python_missing():
    script = ROOT / "scripts" / "install.sh"
    if not script.exists():
        pytest.skip("scripts/install.sh not present")
    text = script.read_text(encoding="utf-8")
    assert "https://astral.sh/uv/install.sh" in text
    assert '"$HOME/.local/bin/uv"' in text
    assert "could not be installed automatically" in text


def test_linux_good_hash_installs_the_appimage(tmp_path, linux_release):
    write_sums(linux_release, {APPIMAGE: sha256(linux_release / APPIMAGE)})
    dest = tmp_path / "bin"
    r = run(tmp_path, linux_release, dest, SAYCLICK_OS="Linux", SAYCLICK_ARCH="x86_64")
    assert r.returncode == 0, r.stdout + r.stderr
    installed = dest / "sayclick"
    assert installed.read_bytes() == (linux_release / APPIMAGE).read_bytes()
    assert os.access(installed, os.X_OK)
    assert not leftovers(tmp_path)


def test_linux_bad_hash_installs_nothing(tmp_path, linux_release):
    write_sums(linux_release, {APPIMAGE: "f" * 64})
    dest = tmp_path / "bin"
    r = run(tmp_path, linux_release, dest, SAYCLICK_OS="Linux", SAYCLICK_ARCH="x86_64")
    assert r.returncode != 0 and "checksum mismatch" in r.stderr
    assert not (dest / "sayclick").exists() and not leftovers(tmp_path)


def test_linux_other_arch_is_refused(tmp_path, linux_release):
    r = run(tmp_path, linux_release, tmp_path / "bin", SAYCLICK_OS="Linux", SAYCLICK_ARCH="aarch64")
    assert r.returncode != 0 and "x86_64" in r.stderr


def test_windows_prints_the_msi_link(tmp_path, linux_release):
    r = run(tmp_path, linux_release, tmp_path / "x", SAYCLICK_OS="MINGW64_NT-10.0")
    assert r.returncode == 0
    assert linux_release.as_uri() + "/Sayclick-windows-x64.msi" in r.stdout
    assert not (tmp_path / "x").exists()


def test_unrendered_template_refuses_to_guess_a_repo(tmp_path):
    if "{{REPO_SLUG}}" not in SCRIPT.read_text(encoding="utf-8"):
        pytest.skip("rendered copy")
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "SAYCLICK_OS": "Linux"}
    r = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "unrendered template" in r.stderr
