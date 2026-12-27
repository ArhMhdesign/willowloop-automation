#!/usr/bin/env python3
"""
WillowLoop main.py
Daily orchestrator: pick topic -> produce -> upload -> report.
"""
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timezone

import state
from topics import TOPICS
import preview
from producer import NoFootage, produce
from uploader import get_youtube_service, upload_video, get_channel_stats
from notifier import send_telegram_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

MAX_FAILURES = 3        # broken downloads, FFmpeg errors ...
MAX_MINUTES = 75        # start no new topic after this, so the step limit is not hit
MAX_NO_FOOTAGE = 20     # topics skipped because stock sites have too little of them


def produce_next(notes):
    """Produce the next topic; if it cannot be produced, move on to another."""
    data = state.load()
    used, music = data.get("used", {}), data.get("music", {})
    failures, skipped, start = 0, [], time.monotonic()
    while failures < MAX_FAILURES and len(skipped) < MAX_NO_FOOTAGE \
            and time.monotonic() - start < MAX_MINUTES * 60:
        idx = state.pick(len(TOPICS))
        topic = TOPICS[idx]
        logger.info(f"Today's topic: {topic['name']}")
        try:
            return (idx, topic) + tuple(produce(topic, idx, used, music))
        except NoFootage as exc:
            logger.info(f"  skipped, {exc}")
            state.drop(idx)
            skipped.append(topic["name"])
        except Exception as exc:
            logger.info(f"Topic '{topic['name']}' failed: {exc}\n{traceback.format_exc()}")
            state.mark_failed(idx)
            notes.append(f"Topic {topic['name']} failed: {exc}")
            failures += 1
        finally:
            if skipped:
                notes[:] = [n for n in notes if not n.startswith("No footage")]
                notes.append("No footage that fits: " + ", ".join(skipped))
    raise RuntimeError(f"No topic could be produced ({failures} failed, {len(skipped)} without footage)")


def main():
    start = datetime.now(timezone.utc)
    logger.info("=" * 60)
    logger.info("WillowLoop - Daily Run Starting")
    logger.info(f"   {start.strftime('%Y-%m-%d %H:%M UTC')}")
    logger.info("=" * 60)

    # The second daily slot is only a safety net for a failed first one.
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule" and state.published_recently():
        logger.info("Already published in the last 12 hours - nothing to do.")
        return 0

    result = {
        "success": False, "topic": None, "main_url": None,
        "short_url": None, "error": None, "notes": [],
    }
    channel_stats = None

    try:
        # Check the YouTube login first: no point rendering if it is revoked.
        youtube = get_youtube_service()

        idx, topic, main_path, short_path, metadata, clips, music = produce_next(result["notes"])
        if os.environ.get("MODE") == "preview":
            preview.make([p for p in (main_path, short_path) if p], clips)
            return 0
        result["topic"] = topic["name"]

        logger.info("Uploading main video ...")
        try:
            main_id, channel_id = upload_video(youtube, main_path, metadata["main"], is_short=False)
        except Exception as exc:
            # 400 = YouTube refuses this very video; anything else is not the topic's fault
            refused = getattr(getattr(exc, "resp", None), "status", None)
            if str(refused) == "400" and "uploadLimit" not in str(exc):
                state.mark_failed(idx)
            else:
                state.release()
            raise
        state.mark_done(idx, clips, music)
        result["main_url"] = f"https://youtu.be/{main_id}"
        result["success"] = True

        # The main video is public; a Short problem must not cause a re-upload.
        logger.info("Uploading Short ...")
        try:
            if not short_path:
                raise RuntimeError("it could not be built")
            short_id, _ = upload_video(youtube, short_path, metadata["short"], is_short=True)
            result["short_url"] = f"https://youtu.be/{short_id}"
        except Exception as exc:
            logger.error(f"Short upload failed: {exc}")
            result["notes"].append(f"Short was not uploaded: {exc}")

        logger.info("Fetching channel stats ...")
        channel_stats = get_channel_stats(youtube, video_id=main_id, channel_id=channel_id)
        logger.info("All done!")

    except Exception as exc:
        if not result["success"]:
            result["error"] = str(exc)
        logger.error(f"Fatal error: {exc}")
        logger.error(traceback.format_exc())

    elapsed_min = int((datetime.now(timezone.utc) - start).total_seconds() // 60)
    try:
        send_telegram_report(result, elapsed_min, channel_stats)
    except Exception as e:
        logger.warning(f"Telegram report failed: {e}")

    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
