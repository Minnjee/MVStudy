"""Read attachment metadata without extracting files to disk."""

from io import BytesIO
from pathlib import PurePosixPath
import stat
import zlib
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

MAX_UPLOAD_BYTES = 10 * 1024**2
MAX_SOURCE_BYTES = 512 * 1024
MAX_EXPANDED_BYTES = 50 * 1024**2
MAX_MEMBERS = 200
LANGUAGES = {".py": "python", ".c": "c", ".h": "c", ".java": "java"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}


class InspectionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _path_parts(name):
    parts = name.removesuffix("/").split("/")
    if (
        len(name) > 1024
        or any(part in {"", ".", ".."} for part in parts)
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or "\\" in name
        or ":" in name
    ):
        raise InspectionError("文件名含越界路径或非法字符。")
    return tuple(parts)


def _describe(name, data, size):
    suffix = PurePosixPath(name).suffix.lower()
    language = LANGUAGES.get(suffix)
    kind = "code" if language else "image" if suffix in IMAGE_EXTENSIONS else "other"
    reason = "unsupported_type"
    if language:
        reason = "source_too_large"
        if size <= MAX_SOURCE_BYTES:
            try:
                text = data.decode("utf-8")
                reason = "unsupported_encoding" if "\0" in text else None
            except UnicodeDecodeError:
                reason = "unsupported_encoding"
    return {
        "name": name, "kind": kind, "byte_size": size, "language": language,
        "reviewable": reason is None, "reason": reason,
    }


def _archive_members(data, on_source):
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_MEMBERS:
                raise InspectionError("压缩包成员数量超过 200 项。", 413)
            if sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES:
                raise InspectionError("压缩包展开大小超过 50 MiB。", 413)
            paths = {}
            for entry in entries:
                parts = _path_parts(entry.orig_filename)
                file_type = stat.S_IFMT(entry.external_attr >> 16)
                expected = stat.S_IFDIR if entry.is_dir() else stat.S_IFREG
                if file_type not in (0, expected):
                    raise InspectionError("压缩包含链接或特殊文件。")
                if parts in paths:
                    raise InspectionError("压缩包含重复路径。")
                paths[parts] = entry.is_dir()
                if entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise InspectionError("压缩包含加密成员或不支持的压缩方式。")
            sorted_paths = sorted(paths)
            for parts, next_parts in zip(sorted_paths, sorted_paths[1:]):
                if not paths[parts] and next_parts[:len(parts)] == parts:
                    raise InspectionError("压缩包内的文件路径与目录冲突。")

            members = []
            for entry in entries:
                if entry.is_dir():
                    continue
                is_source = PurePosixPath(entry.filename).suffix.lower() in LANGUAGES
                with archive.open(entry) as member:
                    if is_source and entry.file_size <= MAX_SOURCE_BYTES:
                        source = member.read(MAX_SOURCE_BYTES + 1)
                    else:
                        source = b""
                        while member.read(64 * 1024):
                            pass
                report = _describe(entry.filename, source, entry.file_size)
                if on_source is not None and report["reviewable"]:
                    on_source(report, source)
                members.append(report)
            return members
    except (BadZipFile, EOFError, UnicodeError, NotImplementedError, zlib.error) as error:
        raise InspectionError("ZIP 文件已损坏或格式无效。") from error


def inspect_attachment(name, data, *, on_source=None):
    """Report one original attachment and its archive members, if any."""
    if len(_path_parts(name)) != 1 or name.endswith("/") or not name.strip():
        raise InspectionError("请使用有效的文件名。")
    if len(data) > MAX_UPLOAD_BYTES:
        raise InspectionError("单个待检查附件超过 10 MiB。", 413)
    if PurePosixPath(name).suffix.lower() == ".zip":
        return {
            "name": name, "kind": "archive", "byte_size": len(data), "language": None,
            "reviewable": False, "reason": None, "members": _archive_members(data, on_source),
        }
    return {**_describe(name, data, len(data)), "members": []}
