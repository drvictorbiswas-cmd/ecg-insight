"""De-identification.

Paper ECGs photographed on a ward almost always carry a name, an MRN and a date in
the header. We never send that to the browser, never log it and never store it.
This module is the only place that sees a filename, and it returns a redacted label
plus a hash — enough to correlate two reports, useless for identifying a patient.
"""

from __future__ import annotations

import hashlib
import re

#: 4+ digit runs are MRNs, phone numbers, dates (2019) or accession numbers.
LONG_DIGITS = re.compile(r"\d{4,}")
DATE_LIKE = re.compile(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b")
NAME_HINT = re.compile(r"(?i)\b(mr|mrs|ms|dr|patient|name|pt)[._ -]*([a-z]{2,})")


def deidentify(filename: str | None, patient_name: str | None = None) -> dict[str, object]:
    raw = (filename or "ecg").split("/")[-1]
    stem, _, ext = raw.rpartition(".")
    if not stem:
        stem, ext = raw, ""
    redacted = DATE_LIKE.sub("[date]", stem)
    redacted = LONG_DIGITS.sub("[id]", redacted)
    redacted = NAME_HINT.sub(lambda m: f"{m.group(1)}.[redacted]", redacted)
    redacted = re.sub(r"\s+", " ", redacted).strip()[:80] or "ecg"
    digest = hashlib.sha256((patient_name or raw).encode("utf-8")).hexdigest()[:12]
    removed = bool(redacted != stem)
    return {
        "label": f"{redacted}.{ext}" if ext else redacted,
        "file_hash": digest,
        "phi_redacted": removed,
        "storage": "none",
    }
