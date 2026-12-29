#!/usr/bin/env python3
"""Update the APL TV SideStore source from official GitHub Releases.

每次运行都会：
1. 只检查版本号最新的 MAX_VERSIONS 个 Release（避免重复下载历史 IPA）；
2. 为新版本下载 IPA、计算 SHA-256 与大小；
3. 把 Release 正文（更新与修复内容）清洗后写入每个版本的 localizedDescription；
4. 按版本号降序排列并保留最新 MAX_VERSIONS 个。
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
NOTES_LIMIT = int(os.environ.get("NOTES_LIMIT", "1800"))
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
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def build_number(key):
    major, minor, patch = key
    return str(major * 10000 + minor * 100 + patch)


def markdown_to_text(md):
    """把 Release 正文的 Markdown 转成 SideStore 里可读的纯文本。"""
    text = md.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text)
    text = re.sub(r"^\s{0,3}>\s?", "", text, flags=re.M)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)\*(?![\w*])", r"\1", text)
    text = re.sub(r"`{1,3}([^`]*)`{1,3}", r"\1", text)
    text = re.sub(r"^\s*[-*+]\s+", "· ", text, flags=re.M)
    text = re.sub(r"^\s*(\d+)\.\s+", r"\1. ", text, flags=re.M)
    text = re.sub(r"^\s*([-*_]\s*){3,}$", "", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def release_notes(release, version):
    body = (release.get("body") or "").strip()
    title = (release.get("name") or "").strip()
    if body:
        text = markdown_to_text(body)
        if len(text) > NOTES_LIMIT:
            cut = text[:NOTES_LIMIT]
            text = cut[: cut.rfind("\n")] if "\n" in cut[NOTES_LIMIT // 2:] else cut
            text = text.rstrip() + "…"
        return text
    if title:
        return f"{title}\n\n该版本未附带更新说明。"
    return f"APL TV {version} 官方 iOS IPA，该版本未附带更新说明。"


def main():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    app = next((a for a in data.get("apps", []) if a.get("bundleIdentifier") == BUNDLE_ID), None)
    if app is None:
        raise SystemExit(f"App {BUNDLE_ID} not found in source.json")

    existing = {v["version"]: v for v in app.get("versions", [])}

    releases, page = [], 1
    while page <= 3:
        batch = gh_json(f"repos/{REPO}/releases?per_page=100&page={page}")
        if not batch:
            break
        releases.extend(batch)
        if len(batch) < 100:
            break
        page += 1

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
    release_by_version = {".".join(str(n) for n in k): r for k, r, _ in candidates}

    for key, release, asset in candidates:
        version = ".".join(str(n) for n in key)
        if version in existing:
            continue
        expected_size = int(asset.get("size") or 0)
        digest = sha256_url(asset["browser_download_url"])
        existing[version] = {
            "version": version,
            "buildVersion": build_number(key),
            "date": release.get("published_at") or release.get("created_at"),
            "localizedDescription": release_notes(release, version),
            "downloadURL": asset["browser_download_url"],
            "size": expected_size,
            "minOSVersion": "16.0",
            "sha256": digest,
        }
        print(f"Added {version} ({existing[version]['buildVersion']}), {expected_size} bytes, {digest}")

    ordered = sorted(existing.values(), key=lambda v: version_key(v["version"]), reverse=True)
    versions = ordered[:MAX_VERSIONS]

    # 每次运行都用 Release 正文刷新更新说明，保证老的条目也能补上内容
    for entry in versions:
        release = release_by_version.get(entry["version"])
        if release is not None:
            entry["localizedDescription"] = release_notes(release, entry["version"])

    app["versions"] = versions
    latest = versions[0]
    data["description"] = (
        f"由 {REPO} 官方 Release IPA 生成；当前最新为 {latest['version']}，"
        f"保留最近 {len(versions)} 个版本，每个版本都附带官方更新与修复说明。"
    )
    app["localizedDescription"] = (
        f"APL TV 是一款播放你自己播放列表的播放器。当前源包含官方 Release "
        f"{', '.join(v['version'] for v in versions)}，每个版本可查看官方更新与修复内容，"
        f"安装后可由 SideStore 重新签名。"
    )

    SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"source.json updated, latest = {latest['version']}")


if __name__ == "__main__":
    main()
