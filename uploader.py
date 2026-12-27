"""
WillowLoop uploader.py
Authenticates with YouTube via OAuth2 refresh token and uploads videos.
"""
import os
import time
import httplib2
import logging
from pathlib import Path

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)

MAX_RETRIES = 5
RETRIABLE_STATUS_CODES = {500, 502, 503, 504}
# A dropped connection resumes the same upload session, so no duplicate video.
NETWORK_ERRORS = (OSError, httplib2.HttpLib2Error)


def get_youtube_service():
    """Build YouTube API client using env-var credentials."""
    creds = Credentials(
        token=None,
        refresh_token=os.environ['YT_REFRESH_TOKEN'],
        client_id=os.environ['YT_CLIENT_ID'],
        client_secret=os.environ['YT_CLIENT_SECRET'],
        token_uri='https://oauth2.googleapis.com/token',
    )
    creds.refresh(Request())
    return build('youtube', 'v3', credentials=creds)


def get_channel_stats(youtube, video_id=None, channel_id=None):
    """
    Fetch channel statistics: subscribers, total views, video count.

    Tries in order:
    1. channel_id directly (from upload response — instant, no scope issues)
    2. mine=True (requires youtube or youtube.readonly scope)
    3. look up channel via video_id (fallback, may fail if video not yet indexed)
    """
    try:
        # Attempt 1: use channel_id extracted from upload response
        if channel_id:
            ch_resp = youtube.channels().list(
                part="statistics",
                id=channel_id
            ).execute()
            if ch_resp.get("items"):
                stats = ch_resp["items"][0]["statistics"]
                return {
                    "subscribers": int(stats.get("subscriberCount", 0)),
                    "views":       int(stats.get("viewCount", 0)),
                    "videos":      int(stats.get("videoCount", 0)),
                }

        # Attempt 2: mine=True (requires youtube or youtube.readonly scope)
        try:
            resp = youtube.channels().list(
                part="statistics",
                mine=True
            ).execute()
            if resp.get("items"):
                stats = resp["items"][0]["statistics"]
                return {
                    "subscribers": int(stats.get("subscriberCount", 0)),
                    "views":       int(stats.get("viewCount", 0)),
                    "videos":      int(stats.get("videoCount", 0)),
                }
        except Exception:
            pass  # Scope may be too narrow — try fallback

        # Attempt 3: derive channel ID from an uploaded video
        if video_id:
            vid_resp = youtube.videos().list(
                part="snippet",
                id=video_id
            ).execute()
            if vid_resp.get("items"):
                channel_id = vid_resp["items"][0]["snippet"]["channelId"]
                ch_resp = youtube.channels().list(
                    part="statistics",
                    id=channel_id
                ).execute()
                if ch_resp.get("items"):
                    stats = ch_resp["items"][0]["statistics"]
                    return {
                        "subscribers": int(stats.get("subscriberCount", 0)),
                        "views":       int(stats.get("viewCount", 0)),
                        "videos":      int(stats.get("videoCount", 0)),
                    }
            else:
                logger.warning(f"Video {video_id} not yet indexed by YouTube API; stats unavailable")

    except Exception as e:
        logger.warning(f"Could not fetch channel stats: {e}")

    return None


def upload_video(youtube, file_path, meta, is_short=False):
    """
    Upload a video file to YouTube.
    meta keys: title, description, tags, category_id, privacy
    Returns (video_id, channel_id) tuple.
    """
    title = meta["title"]
    if is_short and "#shorts" not in title.lower():
        title = title + " #Shorts"

    body = {
        "snippet": {
            "title": title[:100],
            "description": meta["description"][:5000],
            "tags": meta.get("tags", [])[:500],
            "categoryId": meta.get("category_id", "22"),
        },
        "status": {
            "privacyStatus": meta.get("privacy", "public"),
            "selfDeclaredMadeForKids": False,
        },
    }

    file_size_mb = Path(file_path).stat().st_size / 1024 / 1024
    logger.info(f"Uploading: {title[:60]} ({file_size_mb:.0f} MB)")

    media = MediaFileUpload(
        file_path,
        mimetype="video/mp4",
        resumable=True,
        chunksize=10 * 1024 * 1024,
    )
    request = youtube.videos().insert(
        part=",".join(body.keys()),
        body=body,
        media_body=media,
    )

    response = None
    retries  = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                pct = int(status.progress() * 100)
                if pct % 20 == 0:
                    logger.info(f"  Upload progress: {pct}%")
        except HttpError as e:
            if e.resp.status in RETRIABLE_STATUS_CODES:
                retries += 1
                if retries > MAX_RETRIES:
                    raise RuntimeError(f"Upload failed after {MAX_RETRIES} retries: {e}")
                wait = 2 ** retries
                logger.warning(f"Retriable error {e.resp.status}; retrying in {wait}s ...")
                time.sleep(wait)
            else:
                raise
        except NETWORK_ERRORS as e:
            retries += 1
            if retries > MAX_RETRIES:
                raise RuntimeError(f"Upload failed after {MAX_RETRIES} retries: {e}")
            logger.warning(f"Network error during upload ({e}); resuming ...")
            time.sleep(2 ** retries)

    video_id = response["id"]
    channel_id = response.get("snippet", {}).get("channelId")
    logger.info(f"Upload complete -> https://youtu.be/{video_id} (channel: {channel_id})")
    return video_id, channel_id
