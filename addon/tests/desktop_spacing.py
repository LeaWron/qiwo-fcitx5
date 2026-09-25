#!/usr/bin/env python3
"""Verify surrounding text across the real GTK / D-Bus frontend."""
import json
import os
from pathlib import Path
import subprocess
import sys

ADDON = Path(__file__).resolve().parents[1]
OUTPUT = ADDON.parents[1] / "local-artifacts/qiwo-fcitx5-addon"
os.environ["QIWO_FCITX5_ARTIFACTS"] = str(OUTPUT)
os.environ["QIWO_TRIAL_HAS_SPACING"] = "1"
sys.path.insert(0, str(ADDON.parent / "prototype/tests"))
from test_desktop_trial import main, wait_until


def check(env, xdo, snapshot, english):
    def key(*keys):
        subprocess.run([xdo, "key", "--clearmodifiers", *keys], env=env, check=True)
    def type_text(text):
        subprocess.run([xdo, "type", "--clearmodifiers", "--delay", "100", text], env=env, check=True)
    def expect(value):
        def matches():
            try:
                return json.loads(snapshot.read_text()).get("text") == value
            except (OSError, json.JSONDecodeError):
                return False
        wait_until(matches, f"GTK spacing expected {value}", 5)
    # Test-only shortcut explicitly enables the option, regardless of saved state.
    key("ctrl+shift+j")
    if english:
        # Default-English window: enter Chinese, then return to English.
        key("ctrl+a", "BackSpace", "Shift_L")
        type_text("nihao"); key("space", "Shift_L")
        expect("你好")
    else:
        expect("你好")
        key("Shift_L")
    type_text("abc")
    expect("你好 abc")
    # Disabled direct path preserves input exactly.
    key("ctrl+shift+k", "ctrl+a", "BackSpace", "Shift_L")
    type_text("nihao"); key("space", "Shift_L")
    type_text("abc")
    expect("你好abc")
    # Insert Chinese before ASCII: verifies the right-hand GTK context.
    key("ctrl+shift+j", "ctrl+a", "BackSpace")
    type_text("abc"); key("Home", "Shift_L")
    type_text("nihao"); key("space")
    expect("你好 abc")
    print("PASS: GTK Chinese/ASCII boundaries, option enabled/disabled, no duplicate commits")


if __name__ == "__main__":
    user = OUTPUT / "trial-autotest/data/fcitx5/rime"
    user.mkdir(parents=True, exist_ok=True)
    custom = user / "rime_frost.custom.yaml"
    if custom.exists():
        raise RuntimeError("Refusing to overwrite an existing test custom schema")
    custom.write_text("patch:\n  key_binder/bindings/+:\n    - {when: always, accept: Control+Shift+J, set_option: auto_commit_spacing}\n    - {when: always, accept: Control+Shift+K, unset_option: auto_commit_spacing}\n")
    try:
        main(after_input=check)
    finally:
        custom.unlink()
