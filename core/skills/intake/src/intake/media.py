"""Recordings: a video or audio file becomes frames and a timed transcript the agent can read.

ffmpeg (an external tool) cuts the frames on scene change and extracts the audio; the captions are the file's own
(a subtitle track, or a sidecar .vtt/.srt) or, failing both, a local faster-whisper transcription. Nothing here
talks to a service: no recording leaves the machine.
"""

import importlib.util
import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MEDIA_DIR_NAME = "media"
FRAMES_DIR_NAME = "frames"
TRANSCRIPT_NAME = "transcript.vtt"
MEDIA_RECORD_NAME = "media.json"
AUDIO_NAME = "audio.wav"
EMBEDDED_CAPTIONS_NAME = "embedded.vtt"
SKILL_DIR = Path(__file__).resolve().parents[2]
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".wmv"})
AUDIO_EXTENSIONS = frozenset({".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".flac", ".opus", ".wma"})
CAPTION_EXTENSIONS = (".vtt", ".srt")
CAPTIONS_SIDECAR = "sidecar"
CAPTIONS_EMBEDDED = "embedded"
CAPTIONS_TRANSCRIBED = "transcribed"
CAPTIONS_NONE = "none"
VTT_HEADER = "WEBVTT"
VTT_CUE_ARROW = "-->"
AUDIO_SAMPLE_RATE = "16000"
FRAME_WIDTH_LIMIT = 1280
FRAME_JPEG_QUALITY = "4"
WHISPER_COMPUTE_TYPE = "int8"
WHISPER_DEVICE = "cpu"
SHOWINFO_TIME = re.compile(r"pts_time:(?P<seconds>[0-9.]+)")
LANGUAGE_CODE = re.compile(r"^[a-z]{2,3}$")
TOOL_OUTPUT_TAIL_CHARS = 400

DEFAULT_SCENE_THRESHOLD = 0.3
DEFAULT_MIN_GAP_SECONDS = 5.0
DEFAULT_MAX_FRAMES = 40
DEFAULT_TRANSCRIBE_MODEL = "small"


class MediaError(RuntimeError):
    """A recording could not be processed; the message says which step failed."""


class MediaToolMissing(MediaError):
    """A tool a recording needs is not installed; the message names the fix."""


@dataclass(frozen=True)
class MediaSettings:
    scene_threshold: float = DEFAULT_SCENE_THRESHOLD
    min_gap_seconds: float = DEFAULT_MIN_GAP_SECONDS
    max_frames: int = DEFAULT_MAX_FRAMES
    transcribe_model: str = DEFAULT_TRANSCRIBE_MODEL
    language: str | None = None


@dataclass(frozen=True)
class MediaProbe:
    duration_seconds: float | None
    has_video: bool
    has_audio: bool
    subtitle_streams: int


@dataclass(frozen=True)
class Captions:
    kind: str
    path: Path | None = None


@dataclass(frozen=True)
class MediaResult:
    folder: Path
    captions: str
    transcript: Path | None
    frames: int
    summary: dict[str, Any]


def is_media(file_name: str, mime_type: str | None = None) -> bool:
    guessed = mime_type or mimetypes.guess_type(file_name)[0] or ""
    extension = Path(file_name).suffix.lower()
    return extension in VIDEO_EXTENSIONS | AUDIO_EXTENSIONS or guessed.startswith(("video/", "audio/"))


def is_caption_file(path: Path) -> bool:
    return path.suffix.lower() in CAPTION_EXTENSIONS


def clock_text(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600:02d}:{whole % 3600 // 60:02d}:{whole % 60:02d}"


def vtt_time(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    return f"{clock_text(milliseconds / 1000)}.{milliseconds % 1000:03d}"


def require_ffmpeg() -> None:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        raise MediaToolMissing(
            f"{' and '.join(missing)} not on PATH, and a recording needs it: install it with `brew install ffmpeg` "
            "and run again"
        )


def transcriber_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def require_transcriber() -> None:
    if not transcriber_available():
        raise MediaToolMissing(
            "faster-whisper is not installed, and a recording has no captions of its own: install it with "
            f"`uv sync --group media --directory {SKILL_DIR}` and run again"
        )


def run_tool(argv: list[str], step: str) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(argv, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL)
    except OSError as error:
        raise MediaError(f"{step}: could not start {argv[0]} ({error})") from error
    if completed.returncode != 0:
        tail = completed.stderr.strip()[-TOOL_OUTPUT_TAIL_CHARS:]
        raise MediaError(f"{step}: {argv[0]} exited {completed.returncode}: {tail}")
    return completed


def probe_media(path: Path) -> MediaProbe:
    completed = run_tool(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
        f"probing {path.name}",
    )
    report = json.loads(completed.stdout or "{}")
    kinds = [stream.get("codec_type") for stream in report.get("streams", [])]
    try:
        duration = float(report.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    return MediaProbe(
        duration_seconds=duration,
        has_video="video" in kinds,
        has_audio="audio" in kinds,
        subtitle_streams=kinds.count("subtitle"),
    )


def has_cues(path: Path) -> bool:
    return path.is_file() and VTT_CUE_ARROW in path.read_text(encoding="utf-8", errors="replace")


def find_sidecar(original: Path) -> Path | None:
    """`talk.vtt`, `talk.srt`, or a language-tagged `talk.en.vtt`, beside the original file."""
    for extension in CAPTION_EXTENSIONS:
        candidates = [original.with_suffix(extension), *sorted(original.parent.glob(f"{original.stem}.*{extension}"))]
        for candidate in candidates:
            if candidate.is_file() and candidate != original and has_cues(candidate):
                return candidate
    return None


def embedded_captions(path: Path, work_dir: Path) -> Path | None:
    """The first text subtitle track as WebVTT; an image-based track cannot be converted, so it counts as none."""
    work_dir.mkdir(parents=True, exist_ok=True)
    target = work_dir / EMBEDDED_CAPTIONS_NAME
    try:
        run_tool(
            ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(path), "-map", "0:s:0", "-c:s", "webvtt", str(target)],
            f"reading the subtitle track of {path.name}",
        )
    except MediaError:
        target.unlink(missing_ok=True)
        return None
    return target if has_cues(target) else None


def captions_for(path: Path, original: Path | None, probe: MediaProbe, work_dir: Path) -> Captions | None:
    """The file's own captions: a sidecar beside the original, else its subtitle track; None means transcribe."""
    sidecar = find_sidecar(original) if original is not None else None
    if sidecar is not None:
        return Captions(CAPTIONS_SIDECAR, sidecar)
    if probe.subtitle_streams:
        embedded = embedded_captions(path, work_dir)
        if embedded is not None:
            return Captions(CAPTIONS_EMBEDDED, embedded)
    return None


def needs_transcription(path: Path) -> bool:
    """True when the recording has audio and no captions of its own; the subtitle check leaves no file behind."""
    probe = probe_media(path)
    if not probe.has_audio:
        return False
    with tempfile.TemporaryDirectory() as work_dir:
        return captions_for(path, path, probe, Path(work_dir)) is None


def check_tools_for(paths: list[Path]) -> None:
    """Refuse before any work: ffmpeg when there is a recording, faster-whisper when one has no captions."""
    recordings = [path for path in paths if is_media(path.name)]
    if not recordings:
        return
    require_ffmpeg()
    if not transcriber_available() and any(needs_transcription(path) for path in recordings):
        require_transcriber()


def extract_frames(path: Path, frames_dir: Path, settings: MediaSettings) -> list[dict[str, str]]:
    """Scene-change frames at least `min_gap_seconds` apart, at most `max_frames`, each named with its offset."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    selection = (
        f"select='eq(n,0)+gt(scene,{settings.scene_threshold})*gte(t-prev_selected_t,{settings.min_gap_seconds})'"
    )
    completed = run_tool(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(path),
            "-vf", f"{selection},showinfo,scale='min({FRAME_WIDTH_LIMIT},iw)':-2",
            "-fps_mode", "vfr", "-frames:v", str(settings.max_frames), "-q:v", FRAME_JPEG_QUALITY,
            str(frames_dir / "frame-%04d.jpg"),
        ],
        f"extracting frames from {path.name}",
    )
    offsets = [float(found.group("seconds")) for found in SHOWINFO_TIME.finditer(completed.stderr)]
    frames = []
    for position, frame_path in enumerate(sorted(frames_dir.glob("frame-*.jpg")), start=1):
        offset = clock_text(offsets[position - 1]) if position <= len(offsets) else "00:00:00"
        named = frame_path.with_name(f"frame-{position:04d}-{offset.replace(':', '-')}.jpg")
        frame_path.rename(named)
        frames.append({"file": f"{FRAMES_DIR_NAME}/{named.name}", "offset": offset})
    return frames


def extract_audio(path: Path, wav_path: Path) -> None:
    run_tool(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", AUDIO_SAMPLE_RATE,
         str(wav_path)],
        f"extracting the audio of {path.name}",
    )


def transcribe(wav_path: Path, vtt_path: Path, settings: MediaSettings) -> tuple[str | None, int]:
    """Write `vtt_path` from the audio with faster-whisper; returns the language it heard and the cue count."""
    require_transcriber()
    from faster_whisper import WhisperModel  # optional dependency group `media`

    try:
        model = WhisperModel(settings.transcribe_model, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
        segments, info = model.transcribe(str(wav_path), language=settings.language, vad_filter=True)
        cues = [f"{vtt_time(segment.start)} {VTT_CUE_ARROW} {vtt_time(segment.end)}\n{segment.text.strip()}"
                for segment in segments]
    except Exception as error:  # a download, a model name or a decode failure: one message, the cause attached
        raise MediaError(
            f"transcribing {wav_path.name} with the {settings.transcribe_model!r} model failed "
            f"({type(error).__name__}: {error}); the model downloads on first use, so check the network and the name"
        ) from error
    vtt_path.write_text("\n\n".join([VTT_HEADER, *cues]) + "\n", encoding="utf-8")
    return info.language, len(cues)


def process_media(
    media_path: Path, folder: Path, settings: MediaSettings, original: Path | None = None
) -> MediaResult:
    """Frames, `transcript.vtt` and `media.json` in `folder`. `original` is where a sidecar caption may sit."""
    require_ffmpeg()
    probe = probe_media(media_path)
    folder.mkdir(parents=True, exist_ok=True)
    shows_pictures = probe.has_video and media_path.suffix.lower() not in AUDIO_EXTENSIONS  # not cover art
    frames = extract_frames(media_path, folder / FRAMES_DIR_NAME, settings) if shows_pictures else []
    transcript: Path | None = None
    language: str | None = None
    captions_kind = CAPTIONS_NONE
    captions = captions_for(media_path, original, probe, folder)
    if captions is not None:
        transcript = folder / TRANSCRIPT_NAME
        if captions.path.suffix.lower() == ".srt":
            run_tool(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(captions.path), str(transcript)],
                     f"converting {captions.path.name} to WebVTT")
        else:
            shutil.copyfile(captions.path, transcript)
        captions_kind = captions.kind
        (folder / EMBEDDED_CAPTIONS_NAME).unlink(missing_ok=True)
    elif probe.has_audio:
        wav_path = folder / AUDIO_NAME
        extract_audio(media_path, wav_path)
        transcript = folder / TRANSCRIPT_NAME
        try:
            language, _ = transcribe(wav_path, transcript, settings)
        finally:
            wav_path.unlink(missing_ok=True)  # 16 kHz mono is about 2 MB a minute and has no use after the transcript
        captions_kind = CAPTIONS_TRANSCRIBED
    summary = {
        "source_file": media_path.name,
        "kind": "video" if shows_pictures else "audio",
        "duration": clock_text(probe.duration_seconds) if probe.duration_seconds is not None else None,
        "captions": captions_kind,
        "language": language,
        "transcript": TRANSCRIPT_NAME if transcript else None,
        "frames": frames,
        "settings": {
            "scene_threshold": settings.scene_threshold,
            "min_gap_seconds": settings.min_gap_seconds,
            "max_frames": settings.max_frames,
            "transcribe_model": settings.transcribe_model,
            "language": settings.language,
        },
    }
    (folder / MEDIA_RECORD_NAME).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return MediaResult(folder, captions_kind, transcript, len(frames), summary)
