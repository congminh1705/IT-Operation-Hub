from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from uuid import UUID

import pytest

from app.modules.attachments.storage import (
    MAX_BYTES,
    InvalidAttachment,
    LocalStorage,
    S3Object,
    S3Storage,
    Upload,
    stage_batch,
)

PDF = b"%PDF-1.7\n%%EOF"


def pdf(content: bytes = PDF, name: str = "document.pdf") -> Upload:
    return Upload(name, "application/pdf", BytesIO(content))


@pytest.mark.parametrize(
    "invalid",
    [
        lambda: [pdf()] * 6,
        lambda: [pdf(name="../unsafe.pdf")],
        lambda: [pdf(name="file.svg")],
        lambda: [pdf(b"<svg/>")],
        lambda: [pdf(b"%PDF-1.7" + b" " * MAX_BYTES + b"%%EOF")],
        lambda: [Upload("file.pdf", "image/png", BytesIO(PDF))],
        lambda: [pdf(), pdf(b"<svg/>")],
    ],
)
def test_invalid_batch_writes_nothing(
    tmp_path: Path, invalid: Callable[[], list[Upload]]
) -> None:
    root = tmp_path / "private"
    with pytest.raises(InvalidAttachment):
        stage_batch(LocalStorage(root), invalid())
    assert not root.exists()


def test_exact_limit_and_opaque_object_key(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    data = b"%PDF-1.7" + b" " * (MAX_BYTES - len(PDF)) + b"\n%%EOF"
    (staged,) = stage_batch(storage, [pdf(data)])
    assert staged.size == MAX_BYTES
    assert [path.name for path in tmp_path.iterdir()] == [staged.key.hex]
    with storage.open(staged.key) as content:
        assert content.read() == data


def test_partial_storage_failure_rolls_back_batch(tmp_path: Path) -> None:
    class FailingStorage(LocalStorage):
        def put(self, key: UUID, content: bytes, media_type: str) -> None:
            already_staged = any(self.root.iterdir())
            super().put(key, content, media_type)
            if already_staged:
                raise OSError("storage unavailable after write")

    with pytest.raises(OSError):
        stage_batch(FailingStorage(tmp_path), [pdf(), pdf()])
    assert not list(tmp_path.iterdir())


def test_s3_adapter_uses_opaque_keys_and_private_object_operations() -> None:
    class S3Fixture:
        def __init__(self) -> None:
            self.objects: dict[tuple[str, str], bytes] = {}

        def put_object(
            self, *, Bucket: str, Key: str, Body: bytes, ContentType: str
        ) -> object:
            assert ContentType == "application/pdf"
            self.objects[Bucket, Key] = Body
            return {}

        def get_object(self, *, Bucket: str, Key: str) -> S3Object:
            return {"Body": BytesIO(self.objects[Bucket, Key])}

        def delete_object(self, *, Bucket: str, Key: str) -> object:
            self.objects.pop((Bucket, Key), None)
            return {}

    remote = S3Fixture()
    storage = S3Storage(remote, "private-attachments")
    (item,) = stage_batch(storage, [pdf(name="sensitive-filename.pdf")])
    assert list(remote.objects) == [("private-attachments", item.key.hex)]
    with storage.open(item.key) as stream:
        assert stream.read() == PDF
    storage.delete(item.key)
    assert not remote.objects


@pytest.mark.parametrize(
    ("name", "media_type", "data"),
    [
        ("pixel.png", "image/png", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + bytes(13)),
        ("photo.jpeg", "image/jpeg", b"\xff\xd8\xff\xe0\0\x02\xff\xd9"),
        ("pixel.webp", "image/webp", b"RIFF\x0c\0\0\0WEBPVP8L\0\0\0\0"),
    ],
)
def test_supported_image_signatures(
    tmp_path: Path, name: str, media_type: str, data: bytes
) -> None:
    (item,) = stage_batch(
        LocalStorage(tmp_path), [Upload(name, media_type, BytesIO(data))]
    )
    assert item.media_type == media_type and item.size == len(data)
