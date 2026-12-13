"""Bounded, source-agnostic parsing for authorized applicant export files."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Any, Dict, Iterable, List, Optional

from openpyxl import load_workbook

MAX_BYTES = 5 * 1024 * 1024
MAX_RECORDS = 1000
MAX_FIELDS = 50
MAX_FIELD_LENGTH = 10_000
MAX_CELLS = 50_000
MAX_JSON_DEPTH = 20
MAX_ARCHIVE_RATIO = 100
MAX_XLSX_UNCOMPRESSED_BYTES = 25 * 1024 * 1024
CANONICAL_FIELDS = {
    "applicant_id", "source_reference", "candidate_name", "email", "phone",
    "college", "course", "duration", "stipend", "skills", "job_role",
    "requirement_id", "status",
}
_ALLOWED_CONTENT_TYPES = {
    ".csv": {"text/csv", "application/csv", "text/plain"},
    ".json": {"application/json", "text/json"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
}


class ImportValidationError(ValueError):
    """Safe validation failure exposed through a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class ParsedApplicantImport:
    file_format: str
    digest: str
    records: List[Dict[str, Any]]


def parse_applicant_import(filename: str, content_type: str, content: bytes) -> ParsedApplicantImport:
    """Validate and parse an in-memory CSV, XLSX, or JSON export."""
    suffix = PurePosixPath((filename or "").replace("\\", "/")).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".json"}:
        raise ImportValidationError("unsupported_format", "Only CSV, XLSX, and JSON imports are supported.")
    normalized_content_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_content_type and normalized_content_type not in _ALLOWED_CONTENT_TYPES[suffix]:
        raise ImportValidationError("content_type_mismatch", "Declared content type does not match the import format.")
    if not content or len(content) > MAX_BYTES:
        raise ImportValidationError("file_size_invalid", "Import file is empty or exceeds the maximum size.")
    if b"\x00" in content and suffix != ".xlsx":
        raise ImportValidationError("nul_byte", "Text import contains NUL bytes.")

    if suffix == ".csv":
        records = _parse_csv(content)
        file_format = "csv"
    elif suffix == ".json":
        records = _parse_json(content)
        file_format = "json"
    else:
        records = _parse_xlsx(content)
        file_format = "xlsx"
    _validate_records(records)
    return ParsedApplicantImport(file_format=file_format, digest=sha256(content).hexdigest(), records=records)


def validate_mapping(mapping: Optional[Dict[str, str]]) -> Dict[str, str]:
    """Validate an input-header to canonical-field mapping without portal logic."""
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise ImportValidationError("invalid_mapping", "Field mapping must be an object.")
    result: Dict[str, str] = {}
    targets = set()
    for input_name, canonical_name in mapping.items():
        if not isinstance(input_name, str) or not isinstance(canonical_name, str):
            raise ImportValidationError("invalid_mapping", "Mapping keys and values must be strings.")
        if not input_name.strip() or canonical_name not in CANONICAL_FIELDS or canonical_name in targets:
            raise ImportValidationError("invalid_mapping", "Mapping contains an invalid or duplicate canonical field.")
        result[input_name] = canonical_name
        targets.add(canonical_name)
    return result


def apply_mapping(records: Iterable[Dict[str, Any]], mapping: Dict[str, str]) -> List[Dict[str, Any]]:
    """Apply an HR-provided generic mapping while retaining all raw evidence."""
    if not mapping:
        return [dict(record) for record in records]
    mapped_records: List[Dict[str, Any]] = []
    for record in records:
        mapped = dict(record)
        for input_name, canonical_name in mapping.items():
            if input_name in record:
                mapped[canonical_name] = record[input_name]
        mapped_records.append(mapped)
    return mapped_records


def safe_display_value(value: Any) -> Any:
    """Neutralize spreadsheet formulas in preview/export display projections only."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    if isinstance(value, list):
        return [safe_display_value(item) for item in value]
    return value


def _parse_csv(content: bytes) -> List[Dict[str, Any]]:
    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ImportValidationError("invalid_utf8", "CSV must be valid UTF-8.") from exc
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        if not reader.fieldnames or any(not name or name.strip() == "" for name in reader.fieldnames):
            raise ImportValidationError("invalid_headers", "CSV must include non-empty headers.")
        if len(reader.fieldnames) > MAX_FIELDS or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ImportValidationError("invalid_headers", "CSV headers are invalid.")
        records: List[Dict[str, Any]] = []
        cells = 0
        for row in reader:
            if len(records) >= MAX_RECORDS:
                raise ImportValidationError("record_limit", "Import exceeds the record limit.")
            if None in row:
                raise ImportValidationError("malformed_csv", "CSV row has more fields than its header.")
            cells += len(row)
            if cells > MAX_CELLS:
                raise ImportValidationError("cell_limit", "Import exceeds the cell limit.")
            if any(isinstance(value, str) and len(value) > MAX_FIELD_LENGTH for value in row.values()):
                raise ImportValidationError("field_limit", "Import contains an oversized field.")
            records.append(dict(row))
        return records
    except csv.Error as exc:
        raise ImportValidationError("malformed_csv", "CSV content is malformed.") from exc


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ImportValidationError("duplicate_json_key", "JSON contains duplicate keys.")
        result[key] = value
    return result


def _parse_json(content: bytes) -> List[Dict[str, Any]]:
    try:
        data = json.loads(content.decode("utf-8", errors="strict"), object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImportValidationError("malformed_json", "JSON content is malformed.") from exc
    _check_depth(data)
    if isinstance(data, dict):
        if set(data) != {"records"} or not isinstance(data["records"], list):
            raise ImportValidationError("invalid_json_envelope", "JSON object must contain only a records array.")
        data = data["records"]
    if not isinstance(data, list) or any(not isinstance(record, dict) for record in data):
        raise ImportValidationError("non_object_record", "JSON records must be objects.")
    return [dict(record) for record in data]


def _check_depth(value: Any, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise ImportValidationError("json_too_deep", "JSON nesting exceeds the allowed depth.")
    if isinstance(value, dict):
        for child in value.values():
            _check_depth(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            _check_depth(child, depth + 1)


def _parse_xlsx(content: bytes) -> List[Dict[str, Any]]:
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise ImportValidationError("encrypted_xlsx", "Encrypted workbooks are not supported.")
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise ImportValidationError("invalid_xlsx", "XLSX package is invalid.")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        infos = archive.infolist()
        compressed = sum(item.compress_size for item in infos)
        uncompressed = sum(item.file_size for item in infos)
        if (
            uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES
            or (compressed and uncompressed / compressed > MAX_ARCHIVE_RATIO)
        ):
            raise ImportValidationError("suspicious_archive", "XLSX archive compression is unsafe.")
        for item in infos:
            name = item.filename.replace("\\", "/")
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts:
                raise ImportValidationError("unsafe_archive_path", "XLSX archive contains an unsafe path.")
            if "vbaproject.bin" in name.lower() or "externallinks/" in name.lower() or "encryptedpackage" in name.lower():
                raise ImportValidationError("unsafe_xlsx_content", "XLSX contains unsupported active or external content.")
        content_types = archive.read("[Content_Types].xml").lower()
        if b"macroenabled" in content_types:
            raise ImportValidationError("unsafe_xlsx_content", "Macro-enabled workbooks are not supported.")
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
        worksheet = workbook.active
        rows = worksheet.iter_rows(values_only=True)
        headers = next(rows, None)
        if not headers:
            raise ImportValidationError("invalid_headers", "XLSX must include a header row.")
        names = [str(value).strip() if value is not None else "" for value in headers]
        if any(not name for name in names) or len(names) > MAX_FIELDS or len(set(names)) != len(names):
            raise ImportValidationError("invalid_headers", "XLSX headers are invalid.")
        records: List[Dict[str, Any]] = []
        cells = 0
        for row in rows:
            if len(records) >= MAX_RECORDS:
                raise ImportValidationError("record_limit", "Import exceeds the record limit.")
            record = {name: value for name, value in zip(names, row) if value is not None}
            cells += len(record)
            if cells > MAX_CELLS:
                raise ImportValidationError("cell_limit", "Import exceeds the cell limit.")
            if any(isinstance(value, str) and len(value) > MAX_FIELD_LENGTH for value in record.values()):
                raise ImportValidationError("field_limit", "Import contains an oversized field.")
            records.append(record)
        workbook.close()
        return records
    except ImportValidationError:
        raise
    except Exception as exc:
        raise ImportValidationError("invalid_xlsx", "XLSX content is malformed.") from exc


def _validate_records(records: List[Dict[str, Any]]) -> None:
    if len(records) > MAX_RECORDS:
        raise ImportValidationError("record_limit", "Import exceeds the record limit.")
    cells = 0
    for record in records:
        if not isinstance(record, dict) or len(record) > MAX_FIELDS:
            raise ImportValidationError("invalid_record", "Import contains an invalid record.")
        cells += len(record)
        for value in record.values():
            if isinstance(value, str) and len(value) > MAX_FIELD_LENGTH:
                raise ImportValidationError("field_limit", "Import contains an oversized field.")
    if cells > MAX_CELLS:
        raise ImportValidationError("cell_limit", "Import exceeds the cell limit.")
