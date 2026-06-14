from __future__ import annotations

import base64
import gzip
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, TypeVar

from lxml import etree
from loguru import logger

T = TypeVar("T")


class CircuitBreakerOpen(Exception):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: int = 60) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failures = 0
        self.last_failure_ts = 0.0

    def before_call(self) -> None:
        if self.failures >= self.failure_threshold:
            elapsed = time.time() - self.last_failure_ts
            if elapsed < self.recovery_timeout:
                raise CircuitBreakerOpen(
                    f"Circuit breaker aberto: aguardar {self.recovery_timeout - int(elapsed)}s"
                )
            self.failures = 0

    def success(self) -> None:
        self.failures = 0

    def failure(self) -> None:
        self.failures += 1
        self.last_failure_ts = time.time()


def retry_with_backoff(operation: Callable[[], T], retries: int = 3) -> T:
    delays = [1, 3, 8]
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            return operation()
        except Exception as exc:
            last_exc = exc
            if attempt == retries - 1:
                break
            time.sleep(delays[attempt])
    raise last_exc if last_exc else RuntimeError("Falha em retry_with_backoff")


def sanitize_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def decode_doczip_base64(base64_data: str) -> bytes:
    zipped = base64.b64decode(base64_data)
    return gzip.decompress(zipped)


def parse_xml(xml_bytes: bytes) -> etree._Element:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    return etree.fromstring(xml_bytes, parser=parser)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def save_soap_error_dump(request_xml: str, response_xml: str, folder: Path, tag: str) -> None:
    ensure_dir(folder)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    req_file = folder / f"{tag}_{timestamp}_request.xml"
    resp_file = folder / f"{tag}_{timestamp}_response.xml"
    req_file.write_text(request_xml, encoding="utf-8")
    resp_file.write_text(response_xml, encoding="utf-8")
    logger.error("SOAP dump salvo em {} e {}", req_file, resp_file)


def compact_old_xmls(root: Path, older_than_days: int = 60) -> None:
    now = time.time()
    for file in root.rglob("*.xml"):
        age_days = (now - file.stat().st_mtime) / 86400
        if age_days >= older_than_days:
            shutil.make_archive(str(file), "zip", file.parent, file.name)
            file.unlink(missing_ok=True)
