"""
WillowLoop producer.py
Downloads a nature video clip from Pixabay/Pexels (min 2 min),
loops it to 30 minutes via FFmpeg concat+copy,
adds beautiful ambient background music from Pixabay (music only -- no natural audio),
and cuts a 59-second Short (also with music only).
"""
import os
import itertools
import json
import math
import shutil
import time
import logging
import subprocess
import requests
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

PIXABAY_KEY = os.environ.get("PIXABAY_KEY", "")
PEXELS_KEY  = os.environ.get("PEXELS_KEY", "")
WORK_DIR    = "/tmp/willowloop"
HEADERS     = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

LOOP_DURATION    = 1800   # 30 minutes
MIN_CLIP_SECONDS = 120    # require clips >= 2 min so loops are not boring
SHORT_DURATION   = 59     # YouTube Shorts limit

# --- Helpers ------------------------------------------------------------------

def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path

def get_duration(path):
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", path]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120)
    return float(json.loads(result.stdout)["format"]["duration"])

def fetch(url, dest, headers=None, attempts=3, max_seconds=300):
    """Download url to dest. Waits and retries when the CDN rate-limits (429) or fails."""
    for attempt in range(1, attempts + 1):
        wait = 15 * attempt
        try:
            deadline = time.monotonic() + max_seconds
            with requests.get(url, headers=headers or HEADERS, stream=True, timeout=60) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    after = r.headers.get("Retry-After", "")
                    if after.isdigit():
                        wait = min(int(after), 90)
                r.raise_for_status()
                with open(dest, "wb") as f:
                    for chunk in r.iter_content(1024 * 1024):
                        f.write(chunk)
                        if time.monotonic() > deadline:
                            raise TimeoutError(f"download exceeded {max_seconds}s")
            return
        except requests.HTTPError as e:
            code = e.response.status_code
            if attempt == attempts or (code != 429 and code < 500):
                raise
        except (requests.RequestException, TimeoutError):
            if attempt == attempts:
                raise
        time.sleep(wait)


def download_file(url, dest, label="file"):
    logger.info(f"Downloading {label} ...")
    try:
        fetch(url, dest)
        logger.info(f"  -> {os.path.getsize(dest) / 1024 / 1024:.1f} MB saved to {dest}")
        return True
    except Exception as e:
        logger.warning(f"Download failed ({label}): {e}")
        if os.path.exists(dest):
            os.remove(dest)
        return False


def candidate_clips(queries):
    """Pixabay and Pexels clips interleaved, long ones first, so that one site
    being down or rate-limited never leaves the day without a video."""
    out = []
    for min_dur in (MIN_CLIP_SECONDS, 30):
        a = search_pixabay_video(queries, min_duration=min_dur)[:4]
        b = search_pexels_video(queries, min_duration=min_dur)[:4]
        for pair in itertools.zip_longest(a, b):
            for c in pair:
                if c and all((c["source"], c["id"]) != (o["source"], o["id"]) for o in out):
                    out.append(c)
    return out


def check_video(path, min_seconds, max_seconds):
    """Refuse to upload a broken file."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
        capture_output=True, text=True, timeout=120).stdout
    dur = get_duration(path)
    if "video" not in out or "audio" not in out or not min_seconds <= dur <= max_seconds:
        raise RuntimeError(f"Bad output {os.path.basename(path)}: {dur:.0f}s, streams {out.split()}")

# --- Video search --------------------------------------------------------------

def search_pixabay_video(queries, min_duration=MIN_CLIP_SECONDS, min_width=1280):
    results = []
    seen = set()
    for query in queries:
        try:
            r = requests.get(
                "https://pixabay.com/api/videos/",
                params={
                    "key": PIXABAY_KEY, "q": query,
                    "video_type": "film", "per_page": 20,
                    "safesearch": "true", "min_width": min_width,
                },
                timeout=30,
            )
            r.raise_for_status()
            for hit in r.json().get("hits", []):
                if hit["id"] in seen:
                    continue
                dur = hit.get("duration", 0)
                if dur < min_duration:
                    continue
                videos = hit.get("videos", {})
                url = width = None
                for q in ("large", "medium", "small"):
                    v = videos.get(q, {})
                    if v.get("url"):
                        url = v["url"]
                        width = v.get("width", 0)
                        break
                if not url:
                    continue
                results.append({"id": hit["id"], "url": url, "duration": dur,
                                 "width": width, "source": "pixabay"})
                seen.add(hit["id"])
        except Exception as e:
            logger.warning(f"Pixabay video search '{query}': {e}")
    results.sort(key=lambda x: x["duration"], reverse=True)
    return results

def search_pexels_video(queries, min_duration=MIN_CLIP_SECONDS, orientation="landscape"):
    if not PEXELS_KEY:
        return []
    results = []
    seen = set()
    headers = {"Authorization": PEXELS_KEY}
    for query in queries:
        try:
            r = requests.get(
                "https://api.pexels.com/videos/search",
                headers=headers,
                params={"query": query, "per_page": 15, "min_duration": min_duration, "orientation": orientation},
                timeout=30,
            )
            r.raise_for_status()
            for vid in r.json().get("videos", []):
                if vid["id"] in seen:
                    continue
                dur = vid.get("duration", 0)
                if dur < min_duration:
                    continue
                files = sorted(vid.get("video_files", []),
                               key=lambda f: f.get("width") or 0)
                if not files:
                    continue
                # Output is 720p: 4K/8K sources only make the run slower
                f = next((x for x in files if (x.get("width") or 0) >= 1280), files[-1])
                results.append({"id": vid["id"], "url": f["link"], "duration": dur,
                                 "width": f.get("width", 0), "source": "pexels"})
                seen.add(vid["id"])
        except Exception as e:
            logger.warning(f"Pexels search '{query}': {e}")
    results.sort(key=lambda x: x["duration"], reverse=True)
    return results

# --- Music download (direct CDN URLs -- same mechanism as RoarRhythm) ---------

def download_music(url, dest):
    """Download music track from a direct Pixabay CDN URL. No API needed."""
    try:
        logger.info(f"Downloading music: ...{url[-35:]} ...")
        fetch(url, dest, max_seconds=120)
        dur = get_duration(dest)
        if dur < 10:
            logger.warning(f"Music too short ({dur:.0f}s) -- skipping.")
            return False
        logger.info(f"Music downloaded OK: {dur:.0f}s")
        return True
    except Exception as e:
        logger.warning(f"Music download failed ({url[-30:]}): {e}")
        return False

# --- FFmpeg helpers ------------------------------------------------------------

def _run_ffmpeg(cmd, timeout=1800):
    """Run FFmpeg with a hard time limit, so a bad clip cannot hang the day."""
    try:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"FFmpeg exceeded {timeout}s")
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr[-800:]}")
    return result

def normalize_clip(src, dest):
    logger.info("Normalizing clip for clean looping ...")
    _run_ffmpeg([
        "ffmpeg", "-y", "-i", src,
        "-vf", "scale='min(1280,iw)':'min(720,ih)':force_original_aspect_ratio=decrease,pad=ceil(iw/2)*2:ceil(ih/2)*2",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        dest,
    ], timeout=900)
    logger.info(f"Normalized clip: {dest}")

def create_loop_video(clip_path, output_path, duration=LOOP_DURATION):
    clip_dur = get_duration(clip_path)
    n_reps = math.ceil(duration / clip_dur) + 3
    concat_file = clip_path + ".concat.txt"
    abs_clip = os.path.abspath(clip_path)
    with open(concat_file, "w") as f:
        for _ in range(n_reps):
            f.write(f"file '{abs_clip}'\n")
    logger.info(f"Looping {clip_dur:.0f}s clip x{n_reps} -> {duration // 60}min video ...")
    try:
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", concat_file,
            "-t", str(duration),
            "-c:v", "copy", "-c:a", "copy",
            output_path,
        ])
    except RuntimeError:
        logger.warning("Copy-mode failed, re-encoding ...")
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0", "-i", concat_file,
            "-t", str(duration),
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
            "-c:a", "aac", "-b:a", "128k",
            output_path,
        ])
    finally:
        if os.path.exists(concat_file):
            os.remove(concat_file)
    logger.info(f"Loop video ready: {output_path}")
def apply_music_only(video_path, music_path, output_path, music_vol=1.0):
    """
    Replace ALL audio with looping background music.
    Original video audio is completely discarded -- music only.
    """
    logger.info("Adding music-only audio track ...")
    try:
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-i", video_path,
            "-stream_loop", "-1", "-i", music_path,
            "-t", str(LOOP_DURATION),
            "-filter_complex", f"[1:a]volume={music_vol}[mus]",
            "-map", "0:v",
            "-map", "[mus]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            output_path,
        ])
        logger.info(f"Music applied successfully: {output_path}")
        return True
    except RuntimeError as e:
        logger.warning(f"Music application failed: {e}")
        return False

def add_silent_audio(video_path, output_path):
    """Fallback: strip original audio and add silence (no natural sounds)."""
    logger.info("Adding silent audio track (no natural audio) ...")
    _run_ffmpeg([
        "ffmpeg", "-y",
        "-i", video_path,
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-t", str(LOOP_DURATION),
        "-map", "0:v",
        "-map", "1:a",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "128k",
        output_path,
    ])
    logger.info(f"Silent audio applied: {output_path}")

def create_short(main_video_path, output_path, duration=SHORT_DURATION):
    """Cut first duration seconds and crop to 9:16 for YouTube Shorts."""
    logger.info(f"Creating {duration}s Short ...")
    try:
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-i", main_video_path,
            "-t", str(duration),
            "-vf", "crop=ih*9/16:ih,scale=1080:1920",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            output_path,
        ])
    except RuntimeError:
        logger.warning("Vertical crop failed; plain cut fallback.")
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-i", main_video_path,
            "-t", str(duration),
            "-c:v", "copy", "-c:a", "copy",
            output_path,
        ])
    logger.info(f"Short ready: {output_path}")

# --- Main produce function -----------------------------------------------------

def produce(topic):
    """
    Download a long clip (>=2 min), normalize, loop to 30min,
    replace audio with ambient music only (no natural sounds), cut a 59s Short.
    Returns (main_video_path, short_path, metadata_dict).
    """
    shutil.rmtree(WORK_DIR, ignore_errors=True)   # leftovers of a failed topic
    ensure_dir(WORK_DIR)
    slug  = topic["slug"]
    today = datetime.now(timezone.utc).strftime("%Y%m%d")

    # 1. Find clips on both sites and use the first one that downloads and encodes
    logger.info(f"[{topic['name']}] Searching Pixabay and Pexels ...")
    clips = candidate_clips(topic["video_queries"])
    if not clips:
        raise RuntimeError(f"No video clips found for topic: {topic['name']}")

    raw_clip  = os.path.join(WORK_DIR, f"{slug}_raw_{today}.mp4")
    norm_clip = os.path.join(WORK_DIR, f"{slug}_norm_{today}.mp4")
    for clip_info in clips[:8]:
        logger.info(f"Trying clip {clip_info['id']} ({clip_info['duration']}s, {clip_info['source']}) ...")
        if not download_file(clip_info["url"], raw_clip, f"{topic['name']} clip"):
            continue
        try:
            normalize_clip(raw_clip, norm_clip)
            break
        except Exception as e:
            logger.warning(f"Clip {clip_info['id']} could not be encoded: {e}")
        finally:
            if os.path.exists(raw_clip):
                os.remove(raw_clip)
    else:
        raise RuntimeError("Could not download any video clip.")

    # 4. Create 30-min loop
    loop_path = os.path.join(WORK_DIR, f"{slug}_loop_{today}.mp4")
    create_loop_video(norm_clip, loop_path, LOOP_DURATION)
    os.remove(norm_clip)

    # 5. Replace audio with background music only (no natural sounds)
    main_path  = os.path.join(WORK_DIR, f"{slug}_main_{today}.mp4")
    music_path = os.path.join(WORK_DIR, f"{slug}_music_{today}.mp3")
    music_added = False

    # Use direct CDN URLs -- same mechanism as RoarRhythm (Pixabay API has no music support)
    from topics import MUSIC_FALLBACK_URLS
    primary_url = topic.get("music_url")
    music_urls  = ([primary_url] if primary_url else []) + MUSIC_FALLBACK_URLS

    for music_url in music_urls:
        if download_music(music_url, music_path):
            if apply_music_only(loop_path, music_path, main_path):
                music_added = True
                break
        # Clean up failed partial download
        if os.path.exists(music_path):
            try:
                os.remove(music_path)
            except OSError:
                pass

    # Clean up music file if still around
    if os.path.exists(music_path):
        try:
            os.remove(music_path)
        except OSError:
            pass

    if not music_added:
        # All CDN URLs failed -- strip natural audio and add silence
        logger.warning("All music URLs failed -- adding silent audio track.")
        add_silent_audio(loop_path, main_path)

    if os.path.exists(loop_path):
        os.remove(loop_path)

    # 6. Create Short from final video (includes music)
    short_path = os.path.join(WORK_DIR, f"{slug}_short_{today}.mp4")
    create_short(main_path, short_path, duration=SHORT_DURATION)
    check_video(main_path, LOOP_DURATION - 30, LOOP_DURATION + 30)
    check_video(short_path, 15, 60.5)

    # 7. Build metadata
    metadata = {
        "main": {
            "title":       topic["title"],
            "description": topic["description"],
            "tags":        topic["tags"],
            "category_id": topic["category_id"],
            "privacy":     "public",
        },
        "short": {
            "title":       topic["short_title"],
            "description": topic["short_description"],
            "tags":        topic["tags"],
            "category_id": topic["category_id"],
            "privacy":     "public",
        },
    }
    return main_path, short_path, metadata
