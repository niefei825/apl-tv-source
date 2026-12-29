#!/usr/bin/env python3
"""Update the APL TV SideStore source from official GitHub Releases.

Keeps the newest MAX_VERSIONS versions (sorted by version number), computes
SHA-256 and size for newly discovered builds, and rewrites source.json.
"""
import hashlib
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source.json"
REPO = os.environ.get("REPO", "Knikt/APL-TV")
BUNDLE_ID = os.environ.get("BUNDLE_ID", "com.knikt.apltv")
MAX_VERSIONS = int(os.environ.get("MAX_VERSIONS", "5"))
ASSET_NAME = os.environ.get("ASSET_NAME", "apl-tv-ios.ipa")
GH_TOKEN = os.environ.get("GH_TOKEN", "")


def gh_json(path):
    env = os.environ.copy()
    if GH_TOKEN:
        env["GH_TOKEN"] = GH_TOKEN
    out = subprocess.check_output(["gh", "api", path], env=env, text=True)
    return json.loads(out)


def sha256_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "apl-tv-source-bot"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=120) as r:
        for chunk in iter(lambda: r.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def version_key(text):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not m:
        return None
    major, minor, patch = m.group(1), m.group(2), m.group(3) or "0"
    return (int(major), int(minor), int(patch))


def build_number(key):
    # APL TV build 号规则：3.8.8 -> 30808
    major, minor, patch = key
    return str(major * 10000 + minor * 100 + patch)


def release_date(release):
    return release.get("published_at") or release.get("created_at")


def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    app = next((a for a in data.get("apps", []) if a.get("bundleIdentifier") == BUNDLE_ID), None)
    if app is None:
        raise SystemExit(f"App {BUNDLE_ID} not found in source.json")

    existing = {v["version"]: v for v in app.get("versions", [])}

    releases = []
    page = 1
    while page <= 3:
        batch = gh_json(f"repos/{REPO}/releases?per_page=100&page={page}")
        if not batch:
            break
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    # 只处理版本号最新的 MAX_VERSIONS 个候选，避免每次运行都去下载历史版本的 IPA。
    candidates = []
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        asset = next((a for a in release.get("assets", []) if a.get("name") == ASSET_NAME), None)
        if not asset:
            continue
        key = version_key(release.get("tag_name", ""))
        if key is None:
            continue
        candidates.append((key, release, asset))
    candidates.sort(key=lambda item: item[0], reverse=True)
    candidates = candidates[:MAX_VERSIONS]

    for key, release, asset in candidates:
        version = ".".join(str(n) for n in key)
        if version in existing:
            continue
        expected_size = int(asset.get("size") or 0)
        digest = sha256_url(asset["browser_download_url"])
        existing[version] = {
            "version": version,
            "buildVersion": build_number(key),
            "date": release_date(release),
            "localizedDescription": f"APL TV {version} 官方 iOS IPA。",
            "downloadURL": asset["browser_download_url"],
            "size": expected_size,
            "minOSVersion": "16.0",
            "sha256": digest,
        }
        print(f"Added {version} ({existing[version]['buildVersion']}), {expected_size} bytes, {digest}")

    ordered = sorted(existing.values(), key=lambda v: version_key(v["version"]), reverse=True)
    versions = ordered[:MAX_VERSIONS]
    dropped = [v["version"] for v in ordered[MAX_VERSIONS:]]
    if dropped:
        print("Dropped older versions: " + ", ".join(dropped))

    app["versions"] = versions
    latest = versions[0]
    data["description"] = (
        f"由 {REPO} 官方 Release IPA 生成；当前最新为 {latest['version']}，"
        f"保留最近 {len(versions)} 个版本，IPA 直接从 GitHub Releases 下载。"
    )
    app["localizedDescription"] = (
        f"APL TV 是一款播放你自己播放列表的播放器。当前源包含官方 Release "
        f"{', '.join(v['version'] for v in versions)}，安装后可由 SideStore 重新签名。"
    )

    SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"source.json updated, latest = {latest['version']}")


if __name__ == "__main__":
    main()
