---
name: youtube-creators-summary
description: "Use this skill when the user asks to generate a daily intelligence report of new YouTube videos from a specific list of technical and financial creators."
version: 1.2.0
author: Rainbowbreeze
license: MIT
metadata:
  hermes:
    tags: [youtube, monitoring, rss, research, intelligence, rainbowskills]
    category: rainbowskills
---

# YouTube Creators Summary

This skill monitors a curated list of YouTube channels and generates a structured intelligence report for videos published in the last 24 hours. It categorizes creators into "Quick Summary" and "Deep Dive" tiers.

## Trigger
Use this skill when the user or a scheduled cron job asks for the daily YouTube creators intelligence report or a summary of new videos published in the last 24 hours by the monitored channels.

## Workflow
1. **Fetch Data:** Dynamically resolve `<path-to-skill>` relative to the installed skill directory and run:
   ```bash
   python3 <path-to-skill>/scripts/fetch_latest_videos.py --creators "<path-to-skill>/assets/creators.json"
   ```
   This script queries YouTube RSS feeds concurrently and returns a JSON of new non-Short videos. If it exits non-zero, read `stderr` and report the error.
2. **Verify Shorts Exclusion:** `fetch_latest_videos.py` automatically filters out `/shorts/` URLs; do not include any YouTube Shorts in the report.
3. **Analyze Deep Dive Tier (`GROUP_B`):**
   - For each video from a `GROUP_B` ("Deep Dive") creator, delegate full video content summarization to a subagent using the YouTube/video summarization skill configured in the harness (e.g., `youtube-video-summarizer`), formatting the output strictly according to the Deep Dive template below.
   - **Fallback:** If no video summarization skill/tool is available or transcript extraction fails for a specific video, do **not** halt the entire report — fall back to the Quick Summary format using the video's title and RSS description and note briefly that full transcript summarization was unavailable.
4. **Output Format & Delivery:**
   - **Omit all conversational filler** (no greetings, preambles, or closing prompts) and output the report directly as the final response.
   - Wrap **ALL** URLs in angle brackets (`<https://youtube.com/...>`) to suppress chat link previews.
   - Strictly follow this Markdown template (omit any empty group section):
     ```markdown
     # 📺 YouTube Creators Daily Report — [YYYY-MM-DD]

     ## 🔍 Deep Dive (`GROUP_B`)
     ### [Video Title] by `@CreatorName`
     - **Link:** <[URL]>
     - **Headline:** [Catchy, high-level summary of the video's premise]
     - **The Lead:** [2–3 sentences explaining what the video covers and why it matters]
     - **Key Facts:**
       - [Fact 1]
       - [Fact 2]
       - [Fact 3]
       - [Fact 4]
       - [Fact 5]

     ## ⚡ Quick Summary (`GROUP_A`)
     - **[Video Title]** (`@CreatorName`) — <[URL]>
       - **Tags:** `#Tag1`, `#Tag2`
       - **Summary:** [Single-sentence summary based on title and description]
     ```
5. **Validation:** Verify that the report is accurately formatted, every URL is wrapped in `<>`, and no content is truncated.

## Creators List
The full list of monitored creators is maintained in `<path-to-skill>/assets/creators.json`. They are categorized into `GROUP_A` (Quick Summary) and `GROUP_B` (Deep Dive).

## Cron Execution
When running as a scheduled job:
- If no new videos are found across both `GROUP_A` and `GROUP_B`, output exactly `[SILENT]` and nothing else.

## Support Files
- `scripts/fetch_latest_videos.py`: Main data extraction script (concurrent RSS fetcher with timeout and automatic `/shorts/` filtering).
- `assets/creators.json`: JSON file containing the monitored creators.

## Pitfalls
- **Preview Spam:** Forgetting the `<>` wrappers around links can cause enormous video previews in chat clients, making the report unreadable.
- **Partial Feed Errors:** Individual channel RSS failures are logged to `stderr` by `fetch_latest_videos.py` without halting the other channels; still produce the report for all channels that succeeded.
