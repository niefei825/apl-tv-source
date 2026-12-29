#!/usr/bin/env python3
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source.json"
REPO = os.environ.get("REPO", "Knikt/APL-TV")
BUNDLE_ID = os.environ.get("BUNDLE_ID", "com.knikt.apltv")
MAX_VERSIONS = int(os.environ.get("MAX_VERSIONS", "5"))
GH_TOKEN = os.environ.get("GH_TOKEN", "")

def gh_json(path):
    cmd = ["gh", "api", path]
    env = os.environ.copy()
    if GH_TOKEN:
        env["GH_TOKEN"] = GH_TOKEN
    out = subprocess.check_output(cmd, env=env, text=True)
    return json.loads(out)

def sha256_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "apl-tv-source-bot"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as r:
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def parse_build(tag, asset_name):
    m = re.search(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    if not m:
        raise ValueError(f"Cannot parse version from tag {tag}")
    major, minor, patch = map(int, m.groups())
    # APL TV 的 build 号沿用 30807 这种规则：3.8.7 -> 30807。
    # 若作者以后改用其他 build 规则，可从 IPA 的 Info.plist 读取。
    build = f"{major}{minor:02d}{patch:02d}"
    return f"{major}.{minor}.{patch}", build

def release_date(release):
    return release.get("published_at") or release.get("created_at")

def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    app = next((a for a in data.get("apps", []) if a.get("bundleIdentifier") == BUNDLE_ID), None)
    if app is None:
        raise SystemExit(f"App {BUNDLE_ID} not found in source.json")

    releases = gh_json(f"repos/{REPO}/releases?per_page=20")
    versions = app.setdefault("versions", [])
    existing = {v.get("version"): v for v in versions}
    changed = False

    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        tag = release.get("tag_name", "")
        asset = next((a for a in release.get("assets", []) if a.get("name") == "apl-tv-ios.ipa"), None)
        if not asset:
            continue
        version, build = parse_build(tag, asset["name"])
        if version in existing:
            continue

        download_url = asset["browser_download_url"]
        expected_size = int(asset.get("size") or 0)
        digest = sha256_url(download_url)
        item = {
            "version": version,
            "buildVersion": build,
            "date": release_date(release),
            "localizedDescription": f"APL TV {version} 官方 iOS IPA。",
            "downloadURL": download_url,
            "size": expected_size,
            "minOSVersion": "16.0",
            "sha256": digest,
        }
        versions.insert(0, item)
        existing[version] = item
        changed = True
        print(f"Added {version} ({build}), {expected_size} bytes, {digest}")

    versions[:] = versions[:MAX_VERSIONS]
    latest = versions[0]
    data["description"] = (
        f"由 {REPO} 官方 Release IPA 生成；当前最新为 {latest['version']}，"
        f"同时保留最近 {len(versions)} 个版本。IPA 仍从 GitHub Releases 下载。"
    )
    app["localizedDescription"] = (
        f"APL TV 是一款播放你自己播放列表的播放器。当前源包含官方 Release "
        f"{', '.join(v['version'] for v in versions)}，安装后可由 SideStore 重新签名。"
    )

    if changed or True:
        SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
