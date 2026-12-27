"""Hosted macOS smoke tests. Only the bundled synthetic apps are exercised."""

from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import plistlib
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "app" / "build"
SERVER = "http://127.0.0.1:4723"
ANSWER = "GUI fixture answer: first line.\nSecond line is preserved."
W3C_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
PNG = b"\x89PNG\r\n\x1a\n"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_png(path: Path) -> None:
    data = path.read_bytes()
    require(data[:8] == PNG and len(data) > 100, f"Invalid screenshot: {path.name}")


def native_selftest(out: Path) -> None:
    executable = APPS / "Sayclick.app" / "Contents" / "MacOS" / "Sayclick"
    with (out / "process.log").open("w", encoding="utf-8") as log:
        run = subprocess.run(
            [str(executable), "--self-test", str(out)],
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=135,
            check=False,
        )
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    require(run.returncode == 0, "Native self-test exited unsuccessfully; see result.json")
    require(result.get("ok") is True, "Native self-test did not pass")
    require(result.get("disclosure_gate_held") is True, "Disclosure gate did not hold")
    require(result.get("demo") == "done", "Demo task did not finish")
    for name in ("onboarding-model.png", "onboarding-disclosure.png", "onboarding-dry-run.png"):
        check_png(out / name)
    print("PASS: actual Sayclick bundle, Demo task, disclosure and onboarding renders.", flush=True)


class WebDriverError(RuntimeError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


def request(method: str, path: str, payload: dict | None = None, timeout: float = 30):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(SERVER + path, data=body, headers={"Content-Type": "application/json"}, method=method)
    try:
        with urlopen(req, timeout=timeout) as response:
            data = json.load(response)
    except HTTPError as exc:
        data = json.loads(exc.read())
        error = data.get("value", {})
        raise WebDriverError(error.get("error", str(exc.code)), error.get("message", "")) from exc
    value = data.get("value")
    if isinstance(value, dict) and "error" in value:
        raise WebDriverError(value["error"], value.get("message", ""))
    return value


def wait_for(predicate, description: str, timeout: float = 15):
    deadline = time.monotonic() + timeout
    while True:
        try:
            result = predicate()
            if result:
                return result
        except WebDriverError as exc:
            if exc.code not in {"no such element", "stale element reference"}:
                raise
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Timed out waiting for {description}")
        time.sleep(0.3)


def wait_server() -> None:
    def ready() -> bool:
        try:
            value = request("GET", "/status", timeout=2)
            return isinstance(value, dict) and value.get("ready") is True
        except (OSError, URLError, WebDriverError):
            return False

    wait_for(ready, "Appium server readiness", timeout=60)


class Session:
    def __init__(self, session_id: str):
        self.path = "/session/" + session_id

    def get(self, path: str):
        return request("GET", self.path + path)

    def post(self, path: str, body: dict):
        return request("POST", self.path + path, body)

    def find(self, value: str, using: str = "accessibility id") -> str:
        item = wait_for(lambda: self.post("/element", {"using": using, "value": value}), value)
        return item[W3C_ELEMENT]

    def click(self, value: str, using: str = "accessibility id") -> None:
        element = self.find(value, using)
        self.post(f"/element/{element}/click", {})

    def type_text(self, value: str, text: str) -> None:
        element = self.find(value)
        self.post(f"/element/{element}/click", {})
        self.post(f"/element/{element}/value", {"text": text, "value": list(text)})

    def expect_text(self, text: str) -> None:
        wait_for(lambda: text in self.get("/source"), repr(text))

    def capture(self, out: Path, label: str) -> dict:
        # Screenshots are evidence, not the interaction assertion. An OS
        # screenshot permission failure must be visible in the result.
        errors = {}
        try:
            (out / f"{label}.xml").write_text(self.get("/source"), encoding="utf-8")
        except Exception as exc:
            errors["source"] = str(exc)[:500]
        try:
            path = out / f"{label}.png"
            path.write_bytes(base64.b64decode(self.get("/screenshot"), validate=True))
            check_png(path)
        except Exception as exc:
            errors["screenshot"] = str(exc)[:500]
        return errors


@contextmanager
def open_app(name: str, arguments: list[str], environment: dict):
    app = APPS / f"{name}.app"
    with (app / "Contents" / "Info.plist").open("rb") as file:
        bundle_id = plistlib.load(file)["CFBundleIdentifier"]
    caps = {
        "platformName": "Mac",
        "appium:automationName": "Mac2",
        "appium:appPath": str(app),
        "appium:bundleId": bundle_id,
        "appium:arguments": arguments,
        "appium:environment": environment,
        "appium:showServerLogs": True,
        "appium:newCommandTimeout": 120,
    }
    value = request("POST", "/session", {"capabilities": {"alwaysMatch": caps}}, timeout=240)
    session = Session(value["sessionId"])
    try:
        yield session
    finally:
        request("DELETE", session.path, timeout=30)


def fixture_test(session: Session) -> None:
    session.type_text("search-field", "invoice")
    session.click("search-button")
    session.expect_text("Results for invoice")
    session.click("result-2")
    session.expect_text("Opened invoice result 2")
    session.click("send-button")
    session.click("cancel-send")
    session.expect_text("Cancelled")


def answer_test(session: Session) -> None:
    session.expect_text("GUI fixture answer: first line.")
    session.expect_text("Second line is preserved.")
    session.click("answer-copy")
    copied = subprocess.check_output(["pbpaste"], text=True, timeout=10)
    require(copied == ANSWER, "Copy did not preserve the full multiline answer")
    # SwiftUI segmented controls can expose a label instead of a custom ID.
    session.click('identifier == "answer-mode-conversation" OR label == "Conversation" OR name == "Conversation"', "-ios predicate string")
    session.expect_text("GUI fixture question")
    session.expect_text("Second line is preserved.")
    session.click('identifier == "answer-mode-latest" OR label == "Latest answer" OR name == "Latest answer"', "-ios predicate string")
    session.expect_text("Second line is preserved.")
    wait_for(lambda: "GUI fixture question" not in session.get("/source"), "latest answer without conversation")


def appium_smoke(out: Path) -> None:
    results = {}
    cases = [
        ("fixture", "FixtureApp", [], {"FIXTURE_ACTIVATE": "1"}, fixture_test),
        (
            "answer",
            "Sayclick",
            ["--shot", "answer", "--gui-test"],
            {"SAYCLICK_GUI_TEST": "1", "SAYCLICK_KEYCHAIN_SERVICE": "ai.sayclick.gui-tests"},
            answer_test,
        ),
    ]
    try:
        wait_server()
    except Exception as exc:
        (out / "result.json").write_text(json.dumps({"ok": False, "server": str(exc)}, indent=2), encoding="utf-8")
        raise
    for label, name, args, env, test in cases:
        result = {"ok": False}
        try:
            with open_app(name, args, env) as session:
                try:
                    test(session)
                    result["ok"] = True
                finally:
                    result["diagnostics"] = session.capture(out, label)
        except Exception as exc:
            result["ok"] = False
            result["error"] = str(exc)[:2000]
        results[label] = result
        print(f"{label}: {json.dumps(result)}", flush=True)
    ok = all(result["ok"] for result in results.values())
    (out / "result.json").write_text(json.dumps({"ok": ok, "cases": results}, indent=2), encoding="utf-8")
    require(ok, "One or more GUI cases failed; inspect result.json and server.log")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["self-test", "appium"])
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(platform.system() == "Darwin" and os.environ.get("GITHUB_ACTIONS") == "true", "Hosted macOS CI only")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.mode == "self-test":
        native_selftest(out)
    else:
        appium_smoke(out)


if __name__ == "__main__":
    main()
