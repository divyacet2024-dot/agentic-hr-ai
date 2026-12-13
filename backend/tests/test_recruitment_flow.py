from __future__ import annotations

import json
import shutil
import tempfile
import urllib.request
from pathlib import Path

from generate_mock_resumes import create_mock_resumes


def run_recruitment_integration_test(
    upload_url: str = "http://127.0.0.1:8000/api/upload-resumes",
    recruit_url: str = "http://127.0.0.1:8000/api/recruit",
) -> None:
    """Generate mock PDFs, upload them to the API, and assert the recruitment ranking output."""
    temp_dir = tempfile.mkdtemp(prefix="mock-resumes-", dir=str(Path(__file__).resolve().parent))
    created_files = create_mock_resumes(output_dir=temp_dir)

    upload_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    for existing_file in upload_dir.glob("*"):
        if existing_file.is_file():
            existing_file.unlink()

    boundary = "----hrboundary"
    body = bytearray()
    for file_path in created_files:
        with open(file_path, "rb") as handle:
            data = handle.read()
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="files"; filename="{file_path.name}"\r\n'.encode()
        )
        body.extend(b"Content-Type: application/pdf\r\n\r\n")
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())

    upload_request = urllib.request.Request(
        upload_url,
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(upload_request) as response:
        upload_payload = response.read().decode()

    assert "total_uploaded" in upload_payload, upload_payload

    recruit_request = urllib.request.Request(
        recruit_url,
        data=json.dumps(
            {
                "job_role": "Software Engineer",
                "required_skills": ["python", "sql"],
                "minimum_cgpa": 6.0,
                "education": "bachelor",
                "location": "bangalore",
                "experience": "software engineer",
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(recruit_request) as response:
        payload = response.read().decode()

    parsed = json.loads(payload)
    ranked_candidates = parsed["ranked_candidates"]
    # With AI semantic ranking, ineligible candidates are filtered out of the
    # eligible count but still returned (ranked) in the response.
    assert parsed["eligible_candidates"] <= len(ranked_candidates), parsed
    assert len(ranked_candidates) >= 1, ranked_candidates
    assert ranked_candidates[0]["score"] >= ranked_candidates[-1]["score"], ranked_candidates
    assert all(
        candidate.get("eligible", False) is False or candidate.get("score", 0) >= 50
        for candidate in ranked_candidates
    ), ranked_candidates


if __name__ == "__main__":
    run_recruitment_integration_test()
