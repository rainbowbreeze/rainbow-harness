#!/usr/bin/env python3
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sys
from typing import Final, TypedDict
import urllib.request
import xml.etree.ElementTree as ET


YOUTUBE_NS: Final[dict[str, str]] = {
    "ns": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


class VideoEntry(TypedDict):
    video_id: str
    title: str
    published: str
    link: str
    description: str


class CreatorsReport(TypedDict):
    group_a: dict[str, list[VideoEntry]]
    group_b: dict[str, list[VideoEntry]]


def fetch_rss(channel_id: str) -> bytes | None:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req) as response:
            data: bytes = response.read()
            return data
    except Exception:
        return None


def parse_rss(xml_content: bytes) -> list[VideoEntry]:
    root = ET.fromstring(xml_content)
    videos: list[VideoEntry] = []
    now = datetime.now(timezone.utc)
    threshold = now - timedelta(hours=24)

    for entry in root.findall("ns:entry", YOUTUBE_NS):
        published_elem = entry.find("ns:published", YOUTUBE_NS)
        if published_elem is None or published_elem.text is None:
            continue
        published = datetime.fromisoformat(published_elem.text.replace("Z", "+00:00"))
        link_elem = entry.find("ns:link", YOUTUBE_NS)
        if link_elem is None or "href" not in link_elem.attrib:
            continue
        link = link_elem.attrib["href"]

        # Skip YouTube Shorts
        if "/shorts/" in link:
            continue

        if published > threshold:
            media_group = entry.find("media:group", YOUTUBE_NS)
            desc_elem = media_group.find("media:description", YOUTUBE_NS) if media_group is not None else None
            description = desc_elem.text if desc_elem is not None and desc_elem.text is not None else ""
            video_id_elem = entry.find("yt:videoId", YOUTUBE_NS)
            title_elem = entry.find("ns:title", YOUTUBE_NS)
            videos.append(
                {
                    "video_id": video_id_elem.text if video_id_elem is not None and video_id_elem.text is not None else "",
                    "title": title_elem.text if title_elem is not None and title_elem.text is not None else "",
                    "published": published.strftime("%Y-%m-%d %H:%M:%S"),
                    "link": link,
                    "description": description,
                }
            )
    return videos


def _extract_channel_map(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)}


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python fetch_latest_videos.py <path_to_creators.json>", file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], "r", encoding="utf-8") as f:
        raw_creators: object = json.load(f)

    creators = raw_creators if isinstance(raw_creators, dict) else {}
    group_a = _extract_channel_map(creators.get("GROUP_A"))
    group_b = _extract_channel_map(creators.get("GROUP_B"))

    report: CreatorsReport = {"group_a": {}, "group_b": {}}
    for handle, cid in group_a.items():
        xml = fetch_rss(cid)
        if xml:
            v = parse_rss(xml)
            if v:
                report["group_a"][handle] = v
    for handle, cid in group_b.items():
        xml = fetch_rss(cid)
        if xml:
            v = parse_rss(xml)
            if v:
                report["group_b"][handle] = v
    print(json.dumps(report))


if __name__ == "__main__":
    main()
