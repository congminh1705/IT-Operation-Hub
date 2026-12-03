"""Private attachment staging shared by local and object storage."""

from dataclasses import dataclass
from ntpath import isreserved
from pathlib import Path
from typing import BinaryIO, Protocol, TypedDict
from uuid import UUID, uuid4

MAX_FILES = 5
MAX_BYTES = 10_000_000

MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


class InvalidAttachment(ValueError):
    pass


class PrivateStorage(Protocol):
    def put(self, key: UUID, content: bytes, media_type: str) -> None: ...
    def open(self, key: UUID) -> BinaryIO: ...
    def delete(self, key: UUID) -> None: ...


@dataclass(frozen=True)
class LocalStorage:
    root: Path

    def put(self, key: UUID, content: bytes, media_type: str) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.root / key.hex
        with path.open("xb") as stream:
            stream.write(content)

    def open(self, key: UUID) -> BinaryIO:
        return (self.root / key.hex).open("rb")

    def delete(self, key: UUID) -> None:
        (self.root / key.hex).unlink(missing_ok=True)


class S3Client(Protocol):
    def put_object(
        self, *, Bucket: str, Key: str, Body: bytes, ContentType: str
    ) -> object: ...
    def get_object(self, *, Bucket: str, Key: str) -> "S3Object": ...
    def delete_object(self, *, Bucket: str, Key: str) -> object: ...


class S3Object(TypedDict):
    Body: BinaryIO


@dataclass(frozen=True)
class S3Storage:
    """Use a bucket configured with S3 Block Public Access."""

    client: S3Client
    bucket: str

    def put(self, key: UUID, content: bytes, media_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket, Key=key.hex, Body=content, ContentType=media_type
        )

    def open(self, key: UUID) -> BinaryIO:
        return self.client.get_object(Bucket=self.bucket, Key=key.hex)["Body"]

    def delete(self, key: UUID) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key.hex)


@dataclass(frozen=True)
class Upload:
    filename: str
    media_type: str
    stream: BinaryIO


@dataclass(frozen=True)
class StagedAttachment:
    key: UUID
    filename: str
    media_type: str
    size: int


def signed_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if (
        data.startswith(b"RIFF")
        and data[8:12] == b"WEBP"
        and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
        and int.from_bytes(data[4:8], "little") == len(data) - 8
    ):
        return "image/webp"
    if data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"):
        return "application/pdf"
    return None


def validate(upload: Upload) -> bytes:
    name = upload.filename
    if (
        not name
        or name != name.strip()
        or len(name) > 255
        or any(c in name for c in "/\\:")
        or any(not c.isprintable() for c in name)
        or isreserved(name)
    ):
        raise InvalidAttachment("Invalid filename")
    expected = MEDIA_TYPES.get(Path(name).suffix.casefold())
    if expected is None or expected != upload.media_type.casefold():
        raise InvalidAttachment("Unsupported attachment type")
    data = upload.stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise InvalidAttachment("Attachment too large")
    if signed_type(data) != expected:
        raise InvalidAttachment("Attachment content does not match type")
    return data


def stage_batch(
    storage: PrivateStorage, uploads: list[Upload]
) -> list[StagedAttachment]:
    if not 1 <= len(uploads) <= MAX_FILES:
        raise InvalidAttachment("Expected one to five attachments")
    validated = [(upload, validate(upload)) for upload in uploads]
    staged: list[StagedAttachment] = []
    try:
        for upload, content in validated:
            item = StagedAttachment(
                uuid4(), upload.filename, upload.media_type.casefold(), len(content)
            )
            staged.append(item)
            storage.put(item.key, content, item.media_type)
    except Exception as error:
        for item in staged:
            try:
                storage.delete(item.key)
            except Exception as cleanup_error:  # noqa: BLE001 - adapter errors vary
                error.add_note(
                    f"Cleanup required for private object {item.key}: {type(cleanup_error).__name__}"
                )
        raise
    return staged
