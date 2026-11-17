"""Attachments: a PostToolUse hook saves each fetched file to the run's quarantine folder and hands the model
metadata only; the parse cites each file by id and the script copies the ones marked `artifacts` to a topic folder.
A local source's files land in the same folder and manifest. A recording (video or audio) is also split into frames
and a transcript under `media/<id>/`, which the agent reads in place of the bytes.

Every file name and topic comes from untrusted data, so each is reduced to one plain path segment before use.
"""

import asyncio
import base64
import binascii
import hashlib
import json
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any

from claude_agent_sdk import HookCallback, HookContext, HookInput, HookJSONOutput

from intake.config import ATTACHMENT_READER_NAMES, SourceProfile
from intake.media import (
    MEDIA_DIR_NAME,
    MediaError,
    MediaSettings,
    is_media,
    process_media,
)
from intake.workspace import WORKSPACE_ROOT

DEFAULT_ARTIFACTS_DIR = WORKSPACE_ROOT / "artifacts"
ATTACHMENTS_DIR_NAME = "attachments"
ATTACHMENT_MANIFEST_NAME = "attachments.jsonl"
UNPARSED_RESPONSE_NAME = "unparsed-response.json"
FALLBACK_FILE_NAME = "attachment"
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_MEDIA_BYTES = 2 * 1024 * 1024 * 1024
HASH_READ_BYTES = 1024 * 1024
# A recording can take minutes to transcribe; the hook that runs it must outlive that.
MEDIA_HOOK_TIMEOUT_SECONDS = 4 * 60 * 60
MAX_FILE_NAME_LENGTH = 120
QUARANTINE_FILE_MODE = 0o400
HASH_SUFFIX_LENGTH = 8
MAX_MIME_HEADER_BYTES = 256 * 1024
HEADER_BLOCK_ENDS = (b"\r\n\r\n", b"\n\n")
RAW_MESSAGE_FORMAT = "RAW"
STORE_ARTIFACTS = "artifacts"
STORE_NONE = "none"
STORE_CHOICES = frozenset({STORE_ARTIFACTS, STORE_NONE})
ATTACHMENT_ID_PATTERN = re.compile(r"^AT-\d{4}$")
TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
FILE_NAME_CHARACTER_OUTSIDE_SAFE_SET = re.compile(r"[^A-Za-z0-9._ -]")
MIME_HEADER_PATTERN = re.compile(rb"^(MIME-Version|Content-Type):", re.IGNORECASE | re.MULTILINE)
TEXT_MIME_TYPES = frozenset({"application/json", "application/xml", "application/x-ndjson"})
SLACK_CONTENT_KEYS = ("content", "data", "base64")
SLACK_NAME_KEYS = ("name", "filename", "title")
SLACK_MIME_KEYS = ("mimeType", "mime_type", "mimetype")


class AttachmentStoreError(ValueError):
    pass


@dataclass(frozen=True)
class ExtractedFile:
    file_name: str
    mime_type: str
    payload: bytes


@dataclass(frozen=True)
class AttachmentRead:
    """`understood` is False when the response had no shape a reader knows; it is then quarantined whole."""

    files: list[ExtractedFile]
    understood: bool
    origin_ref: str


@dataclass
class SavedAttachment:
    attachment_id: str
    file_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    origin_tool: str
    origin_ref: str
    quarantine_path: str | None
    skipped_reason: str | None = None
    stored_paths: list[str] = field(default_factory=list)
    modified_at: str | None = None
    # A recording's processed output (folder, captions, frames, transcript), or {"problem": ...} when it failed.
    media: dict[str, Any] | None = None


def safe_file_name(untrusted_name: str) -> str:
    base_name = Path(untrusted_name.replace("\\", "/")).name
    cleaned = FILE_NAME_CHARACTER_OUTSIDE_SAFE_SET.sub("_", base_name).lstrip(". ").strip()
    return cleaned[:MAX_FILE_NAME_LENGTH] or FALLBACK_FILE_NAME


def topic_problem(topic: object) -> str | None:
    if not isinstance(topic, str) or not TOPIC_PATTERN.match(topic) or ".." in topic:
        return f"topic {topic!r} must be one folder name: letters, digits, '.', '_' or '-', up to 64 characters"
    return None


def response_texts(tool_response: Any) -> list[str]:
    """MCP results arrive as text blocks, a dict holding them, or a bare string."""
    if isinstance(tool_response, str):
        return [tool_response]
    if isinstance(tool_response, list):
        return [text for item in tool_response for text in response_texts(item)]
    if isinstance(tool_response, dict):
        if isinstance(tool_response.get("text"), str):
            return [tool_response["text"]]
        return [text for value in tool_response.values() for text in response_texts(value)]
    return []


def json_object(text: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def lenient_base64(text: str) -> bytes | None:
    try:
        return base64.urlsafe_b64decode(text.strip() + "=" * (-len(text.strip()) % 4))
    except (binascii.Error, ValueError):
        return None


def header_block(candidate: bytes) -> bytes:
    """Headers end at the first blank line; real mail can carry many kilobytes of transport headers first."""
    head = candidate[:MAX_MIME_HEADER_BYTES]
    ends = [position for position in (head.find(marker) for marker in HEADER_BLOCK_ENDS) if position >= 0]
    return head[: min(ends)] if ends else head


def looks_like_mime(candidate: bytes | None) -> bool:
    return bool(candidate) and bool(MIME_HEADER_PATTERN.search(header_block(candidate)))


def raw_mime_bytes(text: str) -> bytes | None:
    message_object = json_object(text)
    if message_object is not None:
        encoded = message_object.get("raw")
        decoded = lenient_base64(encoded) if isinstance(encoded, str) else None
        return decoded if looks_like_mime(decoded) else None
    as_bytes = text.encode("utf-8", errors="surrogateescape")
    if looks_like_mime(as_bytes):
        return as_bytes
    decoded = lenient_base64(text)
    return decoded if looks_like_mime(decoded) else None


def mime_attachments(raw_message: bytes) -> list[ExtractedFile]:
    message = BytesParser(policy=policy.default).parsebytes(raw_message)
    files = []
    for part in message.walk():
        if part.is_multipart():
            continue
        file_name = part.get_filename()
        if not file_name and part.get_content_disposition() != "attachment":
            continue
        payload = part.get_payload(decode=True) or b""
        files.append(ExtractedFile(file_name or FALLBACK_FILE_NAME, part.get_content_type(), payload))
    return files


def read_raw_message(tool_input: Mapping[str, Any], tool_response: Any) -> AttachmentRead | None:
    """Gmail: only a get_message call with messageFormat=RAW carries the attachment bytes."""
    if tool_input.get("messageFormat") != RAW_MESSAGE_FORMAT:
        return None
    origin_ref = str(tool_input.get("messageId") or "")
    for text in response_texts(tool_response):
        raw_message = raw_mime_bytes(text)
        if raw_message is not None:
            return AttachmentRead(files=mime_attachments(raw_message), understood=True, origin_ref=origin_ref)
    return AttachmentRead(files=[], understood=False, origin_ref=origin_ref)


def first_value(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> str | None:
    return next((mapping[key] for key in keys if isinstance(mapping.get(key), str)), None)


def slack_payload(content: str, mime_type: str) -> bytes:
    if mime_type.startswith("text/") or mime_type in TEXT_MIME_TYPES:
        return content.encode("utf-8")
    try:
        return base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        return content.encode("utf-8")


def read_slack_file(tool_input: Mapping[str, Any], tool_response: Any) -> AttachmentRead:
    file_id = str(tool_input.get("file_id") or "")
    texts = response_texts(tool_response)
    for text in texts:
        file_object = json_object(text)
        content = first_value(file_object, SLACK_CONTENT_KEYS) if file_object else None
        if file_object is None or content is None:
            continue
        mime_type = first_value(file_object, SLACK_MIME_KEYS) or "application/octet-stream"
        file_name = first_value(file_object, SLACK_NAME_KEYS) or file_id
        extracted = ExtractedFile(file_name, mime_type, slack_payload(content, mime_type))
        return AttachmentRead(files=[extracted], understood=True, origin_ref=file_id)
    whole_text = ExtractedFile(f"{file_id}.txt", "text/plain", "\n".join(texts).encode("utf-8"))
    return AttachmentRead(files=[whole_text], understood=True, origin_ref=file_id)


AttachmentReader = Callable[[Mapping[str, Any], Any], AttachmentRead | None]
ATTACHMENT_READERS: dict[str, AttachmentReader] = {"raw_mime": read_raw_message, "slack_file": read_slack_file}
assert set(ATTACHMENT_READERS) == set(ATTACHMENT_READER_NAMES), "config.ATTACHMENT_READER_NAMES is out of step"


def sha256_of_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(HASH_READ_BYTES):
            digest.update(block)
    return digest.hexdigest()


class AttachmentQuarantine:
    """Files land read-only in <source_dir>/attachments/ and are never opened; the manifest lists each one."""

    def __init__(self, source_dir: Path) -> None:
        self.source_dir = source_dir
        self.saved: list[SavedAttachment] = []

    @property
    def attachments_dir(self) -> Path:
        return self.source_dir / ATTACHMENTS_DIR_NAME

    def keep(
        self,
        file_name: str,
        mime_type: str,
        size_bytes: int,
        sha256: str,
        origin_tool: str,
        origin_ref: str,
        write: Callable[[Path], object],
        size_cap: int,
        modified_at: str | None = None,
    ) -> SavedAttachment:
        attachment_id = f"AT-{len(self.saved) + 1:04d}"
        file_name = safe_file_name(file_name)
        saved = SavedAttachment(
            attachment_id=attachment_id,
            file_name=file_name,
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=sha256,
            origin_tool=origin_tool,
            origin_ref=origin_ref,
            quarantine_path=None,
            modified_at=modified_at,
        )
        if size_bytes > size_cap:
            saved.skipped_reason = f"size {size_bytes} bytes is over the {size_cap} byte cap"
        else:
            self.attachments_dir.mkdir(parents=True, exist_ok=True)
            quarantine_path = self.attachments_dir / f"{attachment_id}-{file_name}"
            write(quarantine_path)
            quarantine_path.chmod(QUARANTINE_FILE_MODE)
            saved.quarantine_path = str(quarantine_path)
        self.saved.append(saved)
        self.write_manifest()
        return saved

    def save(self, extracted: ExtractedFile, origin_tool: str, origin_ref: str) -> SavedAttachment:
        return self.keep(
            extracted.file_name,
            extracted.mime_type,
            len(extracted.payload),
            hashlib.sha256(extracted.payload).hexdigest(),
            origin_tool,
            origin_ref,
            lambda target: target.write_bytes(extracted.payload),
            MAX_ATTACHMENT_BYTES,
        )

    def save_file(
        self, source_path: Path, mime_type: str, origin_tool: str, origin_ref: str, modified_at: str
    ) -> SavedAttachment:
        """Copy a file from disk without reading it into memory; a recording may be gigabytes."""
        size_cap = MAX_MEDIA_BYTES if is_media(source_path.name, mime_type) else MAX_ATTACHMENT_BYTES
        return self.keep(
            source_path.name,
            mime_type,
            source_path.stat().st_size,
            sha256_of_file(source_path),
            origin_tool,
            origin_ref,
            lambda target: shutil.copyfile(source_path, target),
            size_cap,
            modified_at,
        )

    def process_recording(
        self, saved: SavedAttachment, settings: MediaSettings, original: Path | None = None
    ) -> None:
        """Frames and a transcript into `media/<id>/`; `original` is where a sidecar caption file may sit."""
        if saved.quarantine_path is None:
            return
        folder = self.source_dir / MEDIA_DIR_NAME / saved.attachment_id
        try:
            result = process_media(Path(saved.quarantine_path), folder, settings, original)
        except MediaError as error:
            saved.media = {"problem": str(error)}
            self.write_manifest()
            raise
        saved.media = {
            "folder": f"{MEDIA_DIR_NAME}/{saved.attachment_id}",
            "captions": result.captions,
            "transcript": f"{MEDIA_DIR_NAME}/{saved.attachment_id}/{result.transcript.name}"
            if result.transcript
            else None,
            "frames": result.frames,
            "duration": result.summary["duration"],
        }
        self.write_manifest()

    def find(self, attachment_id: str) -> SavedAttachment | None:
        return next((saved for saved in self.saved if saved.attachment_id == attachment_id), None)

    def store(self, attachment_id: str, topic: str, artifacts_dir: Path) -> Path:
        """Copy into <artifacts_dir>/<topic>/; an equal file is reused, a different one is never overwritten."""
        problem = topic_problem(topic)
        if problem:
            raise AttachmentStoreError(problem)
        saved = self.find(attachment_id)
        if saved is None:
            raise AttachmentStoreError(f"{attachment_id} is not an attachment saved in this run")
        if saved.quarantine_path is None:
            raise AttachmentStoreError(f"{attachment_id} was not saved: {saved.skipped_reason}")
        topic_dir = artifacts_dir / topic
        first_choice = topic_dir / saved.file_name
        hashed_choice = first_choice.with_name(
            f"{first_choice.stem}-{saved.sha256[:HASH_SUFFIX_LENGTH]}{first_choice.suffix}"
        )
        for candidate in (first_choice, hashed_choice):
            if not candidate.exists():
                topic_dir.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(saved.quarantine_path, candidate)
            elif sha256_of_file(candidate) != saved.sha256:
                continue
            if str(candidate) not in saved.stored_paths:
                saved.stored_paths.append(str(candidate))
                self.write_manifest()
            return candidate
        raise AttachmentStoreError(f"{topic}/{saved.file_name} and its hash-suffixed name hold other files")

    def write_manifest(self) -> None:
        manifest_lines = [json.dumps(asdict(saved), ensure_ascii=False) for saved in self.saved]
        self.source_dir.mkdir(parents=True, exist_ok=True)
        (self.source_dir / ATTACHMENT_MANIFEST_NAME).write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")


def metadata_view(saved: SavedAttachment) -> dict[str, Any]:
    view = {
        "id": saved.attachment_id,
        "file_name": saved.file_name,
        "mime_type": saved.mime_type,
        "size_bytes": saved.size_bytes,
        "saved": saved.quarantine_path is not None,
        "skipped_reason": saved.skipped_reason,
    }
    if saved.media:
        view["recording"] = saved.media
    return view


def metadata_stub(saved: list[SavedAttachment], note: str) -> list[dict[str, str]]:
    stub = {"attachments_saved_by_script": [metadata_view(entry) for entry in saved], "note": note}
    return [{"type": "text", "text": json.dumps(stub, ensure_ascii=False)}]


def build_attachment_capture(
    profile: SourceProfile, quarantine: AttachmentQuarantine, report_problem: Callable[[str], None]
) -> HookCallback:
    """A recording that arrives as an attachment is processed here, so the agent can read it; a failure is reported
    to the run (which then ends non-zero and leaves the cursor alone) and the agent is told it has no transcript."""
    reader = ATTACHMENT_READERS[profile.attachment_reader] if profile.attachment_reader else None
    capture_tool = profile.tool_prefix + profile.attachment_tool if profile.attachment_tool else None

    async def process_recordings(saved: list[SavedAttachment]) -> None:
        for entry in saved:
            if not is_media(entry.file_name, entry.mime_type):
                continue
            try:
                await asyncio.to_thread(quarantine.process_recording, entry, profile.media)
            except MediaError as error:
                report_problem(f"{entry.attachment_id} {entry.file_name}: {error}")

    async def capture(hook_input: HookInput, tool_use_id: str | None, context: HookContext) -> HookJSONOutput:
        if reader is None or hook_input.get("tool_name") != capture_tool:
            return {}
        tool_response = hook_input.get("tool_response")
        read = reader(hook_input.get("tool_input") or {}, tool_response)
        if read is None:
            return {}
        if read.understood:
            saved = [quarantine.save(found, capture_tool, read.origin_ref) for found in read.files]
            await process_recordings(saved)
            note = (
                "Metadata only; the files are kept from you, except a recording: read its transcript and frames "
                "where its `recording` entry says. Cite each id in the attachments field of its row."
            )
        else:
            whole = ExtractedFile(UNPARSED_RESPONSE_NAME, "application/json", json.dumps(tool_response).encode())
            saved = [quarantine.save(whole, capture_tool, read.origin_ref)]
            note = "The script could not read this response and saved it whole for a person; cite it with store none."
        replacement = metadata_stub(saved, note)
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedMCPToolOutput": replacement}}

    return capture


def kept_where(saved: SavedAttachment) -> str:
    if saved.stored_paths:
        return "<br>".join(f"`{path}`" for path in saved.stored_paths)
    if saved.quarantine_path is None:
        return f"not saved: {saved.skipped_reason}"
    return "not kept: quarantine only, deleted with the run folder"


def render_attachment_section(quarantine: AttachmentQuarantine) -> str:
    lines = [
        "## Attachments",
        "",
        "Written by the script from `attachments.jsonl`. The model saw metadata only.",
        "",
        "| Id | File | Type | Size (bytes) | From | Kept at |",
        "|---|---|---|---|---|---|",
    ]
    for saved in quarantine.saved:
        lines.append(
            f"| {saved.attachment_id} | {saved.file_name} | {saved.mime_type} | {saved.size_bytes} "
            f"| {saved.origin_ref} | {kept_where(saved)} |"
        )
    return "\n".join(lines) + "\n"
