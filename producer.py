"""
WillowLoop producer.py
Builds a 30-minute video from several different on-topic scenes with music only,
and a Short from other scenes. Sources: Pixabay and Pexels.
"""
import os
import json
import math
import re
import shutil
import time
import logging
import subprocess
import requests

import relevance
from subjects import MUST
from topics import MUSIC_FALLBACK_URLS, TOPICS

logger = logging.getLogger(__name__)

PIXABAY_KEY = os.environ.get("PIXABAY_KEY", "")
PEXELS_KEY  = os.environ.get("PEXELS_KEY", "")
WORK_DIR    = "/tmp/willowloop"
HEADERS     = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

LOOP_DURATION    = 1800   # 30 minutes
MAX_SCENES       = 10     # different scenes in the main video
MIN_SCENES       = 3
SCENE_SECONDS    = 40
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


def check_video(path, min_seconds, max_seconds):
    """Refuse to upload a broken file."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
        capture_output=True, text=True, timeout=120).stdout
    dur = get_duration(path)
    if "video" not in out or "audio" not in out or not min_seconds <= dur <= max_seconds:
        raise RuntimeError(f"Bad output {os.path.basename(path)}: {dur:.0f}s, streams {out.split()}")

# --- Video search --------------------------------------------------------------

SEARCH_ERRORS = []     # filled when a stock site does not answer


def api_get(url, **kw):
    """Search request; waits when the site asks for a pause (429)."""
    for wait in (20, 45, 0):
        r = requests.get(url, timeout=30, **kw)
        if r.status_code != 429 or not wait:
            break
        time.sleep(wait)
    r.raise_for_status()
    return r


class NoFootage(RuntimeError):
    """Too few clips that really show the topic and were not used recently."""


def _best_file(files, side, target):
    """Smallest file that covers the output size, else the largest one."""
    files = sorted(files, key=lambda f: f.get(side) or 0)
    return next((f for f in files if (f.get(side) or 0) >= target), files[-1])


def search_pixabay(queries, min_duration):
    """Landscape clips with their tags as 'text'. Relevance is judged later."""
    clips = []
    for q in queries:
        try:
            r = api_get("https://pixabay.com/api/videos/", params={
                "key": PIXABAY_KEY, "q": q, "per_page": 100, "safesearch": "true",
                "video_type": "film", "min_width": 1280})
            for hit in r.json().get("hits", []):
                files = [f for f in hit.get("videos", {}).values()
                         if f.get("url") and (f.get("width") or 0) >= 1280
                         and f["width"] >= 1.5 * (f.get("height") or 1)]
                if files and hit.get("duration", 0) >= min_duration and not hit.get("isAiGenerated"):
                    clips.append({"id": hit["id"], "url": _best_file(files, "width", 1920)["url"],
                                  "duration": hit["duration"], "source": "pixabay",
                                  "text": hit.get("tags", ""), "author": hit.get("user_id")})
        except Exception as e:
            SEARCH_ERRORS.append("Pixabay")
            print(f"Pixabay search '{q}': {type(e).__name__}")
    return clips


def search_pexels(queries, min_duration, orientation="landscape"):
    """Clips with the words of their page address as 'text'."""
    clips = []
    side, least = ("width", 1280) if orientation == "landscape" else ("height", 1280)
    for q in queries if PEXELS_KEY else []:
        try:
            r = requests.get("https://api.pexels.com/videos/search", timeout=30,
                             headers={"Authorization": PEXELS_KEY},
                             params={"query": q, "per_page": 80, "orientation": orientation})
            r.raise_for_status()
            for v in r.json().get("videos", []):
                files = [f for f in v.get("video_files", [])
                         if f.get("link") and f.get("file_type") == "video/mp4"
                         and (f.get(side) or 0) >= least]
                if files and v.get("duration", 0) >= min_duration:
                    clips.append({"id": v["id"], "url": _best_file(files, side, 1920)["link"],
                                  "duration": v["duration"], "source": "pexels",
                                  "text": relevance.pexels_text(v.get("url", "")),
                                  "author": (v.get("user") or {}).get("id")})
        except Exception as e:
            SEARCH_ERRORS.append("Pexels")
            print(f"Pexels search '{q}': {type(e).__name__}")
    return clips


# --- Music download (direct CDN URLs -- same mechanism as RoarRhythm) ---------

def make_music(dest):
    """Last resort when no track can be downloaded: a soft pad made by FFmpeg."""
    tone = "+".join(f"0.09*sin(2*PI*{f}*t)*(0.6+0.4*sin(2*PI*t/{p}))"
                    for f, p in ((110, 17), (164.81, 23), (220, 13), (277.18, 19), (329.63, 29)))
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"aevalsrc='{tone}|{tone}':s=44100:d=180", "-af",
         "lowpass=f=900,aecho=0.8:0.7:900|1400:0.35|0.25,afade=t=in:d=4,afade=t=out:st=176:d=4,volume=1.6",
         "-b:a", "192k", str(dest)], check=True, timeout=180)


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

def check_clip(path):
    """Refuse clips with black bars built into the picture, and HDR ones (they look grey)."""
    trc = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=color_transfer", "-of", "default=nw=1", str(path)],
        capture_output=True, text=True, timeout=60).stdout
    info = dict(x.split("=", 1) for x in trc.split() if "=" in x)
    if info.get("color_transfer") in ("smpte2084", "arib-std-b67"):
        raise RuntimeError("HDR clip")
    # Squeezed to 640x360 so that rotated clips need no special care
    out = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-t", "6", "-i", str(path),
         "-vf", "fps=2,scale=640:360,cropdetect=limit=22:round=2:reset=0", "-an", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace", timeout=120).stderr
    found = re.findall(r"x1:(-?\d+) x2:(-?\d+) y1:(-?\d+) y2:(-?\d+)", out)
    if not found:
        return
    x1, x2, y1, y2 = map(int, found[-1])
    left, right, top, bottom = x1, 639 - x2, y1, 359 - y2
    # Real bars are equal on both sides while the other axis is complete;
    # a dark sky, ground or night scene is not
    if (min(left, right) > 20 and abs(left - right) <= 8 and top + bottom < 8) or \
            (min(top, bottom) > 12 and abs(top - bottom) <= 6 and left + right < 8):
        raise RuntimeError("black bars")


def check_brightness(path):
    """Refuse scenes that are practically black for a third of the time or more."""
    out = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path), "-vf",
         "fps=1,scale=160:90,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-",
         "-an", "-f", "null", "-"], capture_output=True, text=True, timeout=180).stdout
    luma = [float(x) for x in re.findall(r"YAVG=([\d.]+)", out)]
    if luma and sum(y < 24 for y in luma) >= len(luma) / 3:      # 16 is pure black
        raise RuntimeError("too dark")


def encode_scene(src, dest, seconds, portrait=False):
    """One scene: exact size and format, no sound, soft fade at both ends."""
    check_clip(src)
    seconds = min(seconds, get_duration(src))
    w, h = (1080, 1920) if portrait else (1920, 1080)
    _run_ffmpeg([
        "ffmpeg", "-y", "-i", src, "-t", f"{seconds:.3f}",
        "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase:out_range=tv:out_color_matrix=bt709,crop={w}:{h},setsar=1,fps=30,"
               f"fade=t=in:d=0.8,fade=t=out:st={max(seconds - 0.8, 0):.3f}:d=0.8,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-maxrate", "6M", "-bufsize", "12M", "-g", "60", dest,
    ], timeout=600)
    if get_duration(dest) < 3:
        raise RuntimeError("scene is empty")
    check_brightness(dest)


def build_scenes(clips, count, seconds, prefix, portrait=False):
    """Download and encode clips until there are enough; bad ones are skipped."""
    scenes = []
    for c in clips[:count * 3]:
        if len(scenes) >= count:
            break
        raw = os.path.join(WORK_DIR, "raw.mp4")
        out = os.path.join(WORK_DIR, f"{prefix}_{len(scenes):02d}.mp4")
        if not download_file(c["url"], raw, f"{relevance.key(c)} [{c['text'][:70]}]"):
            continue
        try:
            encode_scene(raw, out, seconds, portrait)
            scenes.append((out, c))
        except Exception as e:
            logger.warning(f"{relevance.key(c)} could not be encoded: {e}")
        finally:
            if os.path.exists(raw):
                os.remove(raw)
    return scenes


def join(scenes, music, output, seconds, music_start=0):
    """Play the scenes in turn, repeated up to `seconds`, with music only."""
    one_round = sum(get_duration(p) for p, _ in scenes)
    listing = output + ".txt"
    with open(listing, "w") as f:
        for _ in range(math.ceil(seconds / one_round) + 1):
            for p, _c in scenes:
                f.write(f"file '{os.path.abspath(p)}'\n")
    _run_ffmpeg([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listing,
        # finite loop: endless input has made FFmpeg hang on GitHub
        "-stream_loop", str(int((seconds + music_start) // get_duration(music)) + 1),
        "-ss", str(music_start), "-i", music,
        "-map", "0:v", "-map", "1:a", "-t", f"{seconds:.3f}",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-af", f"afade=t=in:d=2,afade=t=out:st={seconds - 3:.3f}:d=3",
        "-movflags", "+faststart", output,
    ])


# --- Main produce function -----------------------------------------------------

def find_clips(topic, idx, used):
    """On-topic landscape and portrait clips, new ones first."""
    SEARCH_ERRORS.clear()
    q, must = topic["video_queries"], MUST[idx]
    wide = relevance.select(search_pixabay(q, 12) + search_pexels(q, 12), must, used)
    tall = relevance.select(search_pexels(q[:2], 8, "portrait"), must, used)
    logger.info(f"[{topic['name']}] on-topic clips: {len(wide)} wide, {len(tall)} tall")
    return wide, tall


def produce(topic, idx, used, music_used):
    """
    30 minutes of several different scenes of the topic with music, plus a Short
    made of other scenes. Returns (main_path, short_path, metadata, clip_keys, music_url).
    """
    shutil.rmtree(WORK_DIR, ignore_errors=True)   # leftovers of a failed topic
    ensure_dir(WORK_DIR)

    wide, tall = find_clips(topic, idx, used)
    if len(wide) < MIN_SCENES:
        if SEARCH_ERRORS:
            raise RuntimeError(f"Search is down: {sorted(set(SEARCH_ERRORS))}")
        raise NoFootage(f"only {len(wide)} new on-topic clips")

    # Longer scenes are calmer, so prefer them among the best candidates
    top = sorted(wide[:MAX_SCENES * 2], key=lambda c: -min(c["duration"], SCENE_SECONDS))
    main = build_scenes(top + wide[MAX_SCENES * 2:], MAX_SCENES, SCENE_SECONDS, "main")
    if len(main) < MIN_SCENES:
        raise NoFootage(f"only {len(main)} usable clips")
    # Least recently used track first; the topic's own track wins a tie
    tracks = dict.fromkeys([topic.get("music_url")] + MUSIC_FALLBACK_URLS
                           + [t.get("music_url") for t in TOPICS])
    tracks = sorted((u for u in tracks if u), key=lambda u: music_used.get(u, ""))
    music = os.path.join(WORK_DIR, "music.mp3")
    music_url = next((u for u in tracks if download_music(u, music)), None)
    if not music_url:
        make_music(music)

    main_path  = os.path.join(WORK_DIR, "FINAL_main.mp4")
    short_path = os.path.join(WORK_DIR, "FINAL_short.mp4")
    logger.info(f"Joining {len(main)} scenes into {LOOP_DURATION // 60} minutes ...")
    join(main, music, main_path, LOOP_DURATION)
    check_video(main_path, LOOP_DURATION - 30, LOOP_DURATION + 30)

    # The main video is ready: a problem with the Short must not throw it away
    short = []
    try:
        taken = {relevance.key(c) for _, c in main}
        others = [c for c in tall + wide if relevance.key(c) not in taken]
        short = build_scenes(others, 4, 14, "short", portrait=True)
        if not short:                                  # nothing else: reframe a main scene
            short = build_scenes([main[-1][1]], 1, 40, "short", portrait=True)
        short_len = min(SHORT_DURATION, sum(get_duration(p) for p, _ in short) - 0.2)
        join(short, music, short_path, short_len, 30 if get_duration(music) > 100 else 0)
        check_video(short_path, 6, 60.5)
    except Exception as e:
        logger.warning(f"No Short today: {e}")
        short, short_path = [], None

    common = {"tags": topic["tags"], "category_id": topic["category_id"], "privacy": "public"}
    metadata = {
        "main":  {"title": topic["title"], "description": topic["description"], **common},
        "short": {"title": topic["short_title"], "description": topic["short_description"], **common},
    }
    clips = [relevance.key(c) for _, c in main + short]
    return main_path, short_path, metadata, clips, music_url
