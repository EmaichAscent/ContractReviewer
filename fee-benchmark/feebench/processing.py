"""Processing status, automatic reading, retries, and Admin 'Read existing files'
(CLI-US-027). The worker runs inside this app. It does not add a Railway service
or a new environment variable.
"""
from __future__ import annotations

import logging
import shutil
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

from flask import Flask
from sqlalchemy import text

from . import audit
from .db import all_rows, one, run
from .duplicates import NearDuplicates
from .extract import FeeExtractor, FeeFinder
from .reading import DocumentReader, ReadFailure
from .records import Result
from .storage import ObjectStore, open_path
from .suggest import ClassificationSuggest, DateSuggest
from .timeutil import now

log = logging.getLogger("feebench.processing")

STATUSES = ("Uploaded", "Reading", "Read", "Extracting", "Extracted", "Not applicable", "Failed")
FAILURES = ("Password protected", "Corrupt file", "No text found after OCR", "Timed out", "No data found")
RETRY_LIMIT = 3
RETRY_WAIT = timedelta(minutes=2)
STEP_LIMIT = timedelta(minutes=10)
NON_AGREEMENT = ("template", "sample", "draft", "proposal", "scorecard", "form", "other")


class Processing:
    MSG_NONE_WAITING = "There are no files waiting to be read."

    @staticmethod
    def queue_upload(conn, file_id: int) -> None:
        run(conn, """UPDATE stored_files
                        SET processing_status='Uploaded', read_queued=true, failure_reason=NULL,
                            retry_count=0, next_retry_at=NULL
                      WHERE id=:id""", id=file_id)
        Processing._event(conn, file_id, "Uploaded")

    @staticmethod
    def display(row: dict) -> str:
        status = row.get("processing_status") or "Uploaded"
        if status == "Failed" and row.get("failure_reason"):
            return f"Failed: {row['failure_reason']}"
        if status == "Extracted":
            count = int(row.get("fee_count") or 0)
            noun = "fee" if count == 1 else "fees"
            return f"Extracted, {count} {noun} found"
        return status

    @staticmethod
    def after_classify(conn, file_id: int) -> None:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id", id=file_id)
        if row is None or row["removed_at"] is not None:
            return
        if row["processing_status"] not in ("Read", "Not applicable", "Extracted"):
            return
        if row["classification"] in NON_AGREEMENT:
            if row["processing_status"] != "Not applicable":
                run(conn, "UPDATE stored_files SET processing_status='Not applicable' WHERE id=:id", id=file_id)
                Processing._event(conn, file_id, "Not applicable")
            run(conn, "UPDATE stored_files SET fee_count=0, extract_queued=false WHERE id=:id", id=file_id)
        elif row["classification"] in ("agreement", "unclassified") and row["processing_status"] == "Not applicable":
            run(conn, "UPDATE stored_files SET processing_status='Read' WHERE id=:id", id=file_id)
            Processing._event(conn, file_id, "Read")
            row = one(conn, "SELECT * FROM stored_files WHERE id=:id", id=file_id)
        if Processing.eligible(row) and row["processing_status"] in ("Read", "Extracted"):
            Processing.extract_file(conn, file_id)

    @staticmethod
    def retry(conn, file_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if row["removed_at"] is not None:
            return Result(False, "File is removed")
        if row["processing_status"] != "Failed":
            return Result(False, "Only a Failed file can be retried")
        run(conn, """UPDATE stored_files
                        SET processing_status='Reading', failure_reason=NULL, retry_count=0,
                            next_retry_at=NULL, read_queued=true, step_started_at=:t
                      WHERE id=:id""", t=now(), id=file_id)
        Processing._event(conn, file_id, "Reading")
        audit.record(conn, action="file.retry", object_type="file", object_id=file_id, actor=actor,
                     old={"processing_status": "Failed", "failure_reason": row["failure_reason"]},
                     new={"processing_status": "Reading"})
        return Result(True, "Retry started")

    @staticmethod
    def read_existing(conn, actor: dict) -> Result:
        rows = all_rows(conn, """SELECT id FROM stored_files
                                  WHERE removed_at IS NULL AND processing_status='Uploaded'
                                  ORDER BY id FOR UPDATE""")
        if not rows:
            return Result(True, Processing.MSG_NONE_WAITING)
        ids = [row["id"] for row in rows]
        for file_id in ids:
            run(conn, "UPDATE stored_files SET read_queued=true WHERE id=:id", id=file_id)
        audit.record(conn, action="file.read_existing", object_type="library", object_id="uploaded",
                     actor=actor, details={"queued": len(ids), "file_ids": ids})
        result = Result(True, f"{len(ids)} file{'s' if len(ids) != 1 else ''} queued to be read.")
        result.queued = ids
        return result

    @staticmethod
    def waiting_count(conn) -> int:
        from .db import scalar
        return scalar(conn, """SELECT count(*) FROM stored_files
                                WHERE removed_at IS NULL AND processing_status='Uploaded'""") or 0

    @staticmethod
    def _event(conn, file_id: int, status: str) -> None:
        run(conn, "INSERT INTO file_processing_events (file_id, status, occurred_at) VALUES (:id, :s, :t)",
            id=file_id, s=status, t=now())

    @staticmethod
    def process_one(app: Flask) -> bool:
        """Claim and read one queued file. Returns True when a file was claimed."""
        engine = app.extensions["feebench_engine"]
        root = app.extensions["feebench_storage"]
        clock = app.config.get("CLOCK")
        with app.app_context():
            moment = clock() if clock else now()
            with engine.begin() as conn:
                Processing._fail_timed_out(conn, moment)
                row = one(conn, """SELECT * FROM stored_files
                                    WHERE removed_at IS NULL
                                      AND (
                                        (read_queued=true AND processing_status IN ('Uploaded','Reading'))
                                        OR (processing_status='Failed' AND next_retry_at IS NOT NULL
                                            AND next_retry_at <= :t AND retry_count <= :lim)
                                      )
                                    ORDER BY id
                                    FOR UPDATE SKIP LOCKED
                                    LIMIT 1""", t=moment, lim=RETRY_LIMIT)
                if row is None:
                    return False
                run(conn, """UPDATE stored_files
                                SET processing_status='Reading', failure_reason=NULL,
                                    step_started_at=:t, read_queued=false, next_retry_at=NULL
                              WHERE id=:id""", t=moment, id=row["id"])
                Processing._event(conn, row["id"], "Reading")
                file_id = row["id"]
                storage_key = row["storage_key"]
                original_name = row["original_name"]
                started = moment
                hook = app.config.get("READ_STEP_HOOK")
            finished = started
            try:
                if hook:
                    hook(file_id)
                with app.app_context():
                    finished = clock() if clock else now()
                if finished - started > STEP_LIMIT:
                    raise ReadFailure("Timed out")
                path = open_path(root, storage_key)
                result = Processing._read_named_copy(path, original_name)
                with app.app_context():
                    finished = clock() if clock else now()
                if finished - started > STEP_LIMIT:
                    raise ReadFailure("Timed out")
                Processing._store_success(engine, root, file_id, result, finished)
            except ReadFailure as exc:
                Processing._store_failure(engine, file_id, exc.reason, finished)
            except Exception as exc:
                log.error("reading failed file_id=%s error=%s", file_id, type(exc).__name__)
                Processing._store_failure(engine, file_id, "Corrupt file", finished)
            return True

    @staticmethod
    def _read_named_copy(path: Path, original_name: str):
        """Readers and LibreOffice use the file extension, but stored keys have none."""
        suffix = Path(original_name).suffix.lower() or path.suffix
        folder = Path(tempfile.mkdtemp(prefix="cli-read-"))
        named = folder / ("source" + suffix)
        try:
            shutil.copyfile(path, named)
            return DocumentReader.read(named, original_name)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def drain(app: Flask, limit: int = 200) -> int:
        done = 0
        for _ in range(limit):
            if not Processing.process_one(app):
                break
            done += 1
        return done

    @staticmethod
    def eligible(row: dict) -> bool:
        if row is None or row.get("removed_at") is not None:
            return False
        if row.get("duplicate_excluded"):
            return False
        return row.get("classification") == "agreement"

    @staticmethod
    def extract_file(conn, file_id: int) -> int:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if not Processing.eligible(row):
            return 0
        if row["processing_status"] not in ("Read", "Extracted", "Extracting"):
            return 0
        run(conn, """UPDATE stored_files
                        SET processing_status='Extracting', extract_queued=false, step_started_at=:t
                      WHERE id=:id""", t=now(), id=file_id)
        Processing._event(conn, file_id, "Extracting")
        FeeExtractor.replace_proposed(conn, file_id)
        found = FeeFinder.find(conn, file_id)
        FeeExtractor.save_found(conn, file_id, found)
        count = FeeExtractor.count_current(conn, file_id)
        run(conn, """UPDATE stored_files
                        SET processing_status='Extracted', fee_count=:c, step_started_at=NULL
                      WHERE id=:id""", c=count, id=file_id)
        Processing._event(conn, file_id, "Extracted")
        audit.record(conn, action="file.extract", object_type="file", object_id=file_id, actor=None,
                     actor_email="system:extract", details={"fees_found": count})
        log.info("extract finished file_id=%s fees_found=%s", file_id, count)
        return count

    @staticmethod
    def _fail_timed_out(conn, moment) -> None:
        rows = all_rows(conn, """SELECT id, step_started_at FROM stored_files
                                  WHERE processing_status='Reading' AND step_started_at IS NOT NULL""")
        for row in rows:
            started = row["step_started_at"]
            if started is not None and moment - started > STEP_LIMIT:
                run(conn, """UPDATE stored_files
                                SET processing_status='Failed', failure_reason='Timed out',
                                    next_retry_at=:n, retry_count=retry_count+1
                              WHERE id=:id""",
                    n=moment + RETRY_WAIT, id=row["id"])
                Processing._event(conn, row["id"], "Failed")
            run(conn, "UPDATE file_processing_events SET occurred_at=:t WHERE id=(SELECT max(id) FROM file_processing_events WHERE file_id=:id)",
                t=moment, id=row["id"])

    @staticmethod
    def _store_success(engine, root: Path, file_id: int, result, moment) -> None:
        pdf_key = None
        if result.pdf_copy:
            pdf_key = ObjectStore.save_bytes(root, result.pdf_copy)
        with engine.begin() as conn:
            row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
            if row is None:
                return
            run(conn, "DELETE FROM file_pages WHERE file_id=:id", id=file_id)
            run(conn, "DELETE FROM file_tables WHERE file_id=:id", id=file_id)
            run(conn, "DELETE FROM file_sheets WHERE file_id=:id", id=file_id)
            for page in result.pages:
                run(conn, """INSERT INTO file_pages
                               (file_id, page_number, body, page_kind, ocr_applied, ocr_confidence,
                                low_quality, rotation, cells)
                             VALUES (:f, :n, :b, :k, :o, :c, :l, :r, CAST(:cells AS jsonb))""",
                    f=file_id, n=page.page_number, b=page.body, k=page.page_kind, o=page.ocr_applied,
                    c=page.ocr_confidence, l=page.low_quality, r=page.rotation,
                    cells=None if page.cells is None else __import__("json").dumps(page.cells))
            page_rows = [{"page_number": page.page_number, "body": page.body} for page in result.pages]
            for index, grid in enumerate(result.tables, start=1):
                from .extract import FeeFinder
                page_number = FeeFinder._page_for_grid(page_rows, grid)
                run(conn, """INSERT INTO file_tables (file_id, table_index, grid, page_number)
                             VALUES (:f, :i, CAST(:g AS jsonb), :p)""",
                    f=file_id, i=index, g=__import__("json").dumps(grid), p=page_number)
            for sheet in result.sheets:
                run(conn, """INSERT INTO file_sheets (file_id, sheet_name, hidden, grid, merged)
                             VALUES (:f, :n, :h, CAST(:g AS jsonb), CAST(:m AS jsonb))""",
                    f=file_id, n=sheet["name"], h=sheet["hidden"],
                    g=None if sheet["grid"] is None else __import__("json").dumps(sheet["grid"], default=str),
                    m=__import__("json").dumps(sheet.get("merged") or []))
            status = "Read"
            if row["classification"] in NON_AGREEMENT:
                status = "Not applicable"
            run(conn, """UPDATE stored_files
                            SET processing_status=:s, failure_reason=NULL, next_retry_at=NULL,
                                read_queued=false, contains_tracked_changes=:tr, pdf_copy_key=:p,
                                hidden_sheet_notes=:h, fee_count=0, step_started_at=NULL
                          WHERE id=:id""",
                s=status, tr=result.contains_tracked_changes, p=pdf_key,
                h="\n".join(result.hidden_notes), id=file_id)
            Processing._event(conn, file_id, status)
            pages = all_rows(conn, "SELECT * FROM file_pages WHERE file_id=:id ORDER BY page_number", id=file_id)
            first = pages[0]["body"] if pages else ""
            ClassificationSuggest.store(conn, file_id, row["original_name"], first)
            DateSuggest.store(conn, file_id, pages)
            NearDuplicates.refresh_file(conn, file_id)
            fresh = one(conn, "SELECT * FROM stored_files WHERE id=:id", id=file_id)
            if Processing.eligible(fresh) and status == "Read":
                Processing.extract_file(conn, file_id)
        log.info("read finished file_id=%s pages=%s", file_id, len(result.pages))

    @staticmethod
    def _store_failure(engine, file_id: int, reason: str, moment) -> None:
        if reason not in FAILURES:
            reason = "Corrupt file"
        with engine.begin() as conn:
            row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
            if row is None:
                return
            retries = int(row["retry_count"] or 0)
            if retries < RETRY_LIMIT:
                run(conn, """UPDATE stored_files
                                SET processing_status='Failed', failure_reason=:r,
                                    retry_count=:c, next_retry_at=:n, read_queued=false,
                                    step_started_at=NULL
                              WHERE id=:id""",
                    r=reason, c=retries + 1, n=moment + RETRY_WAIT, id=file_id)
                log.warning("file %s retry %s/3 scheduled", file_id, retries + 1)
            else:
                run(conn, """UPDATE stored_files
                                SET processing_status='Failed', failure_reason=:r,
                                    retry_count=:c, next_retry_at=NULL, read_queued=false,
                                    step_started_at=NULL
                              WHERE id=:id""",
                    r=reason, c=retries, id=file_id)
            Processing._event(conn, file_id, "Failed")
        log.info("read failed file_id=%s", file_id)


class ExtractExisting:
    """Go-live pull-out of fees from files already read (Decision Q1).

    Runs automatically, is safe to run twice, and records counts only.
    Eligibility stays in Processing.eligible so the rule can change in one place.
    Which files get fees pulled out is still limited to Agreement files.
    """

    @staticmethod
    def run(app: Flask) -> dict:
        engine = app.extensions["feebench_engine"]
        files_processed = 0
        fees_found = 0
        failures = 0
        with engine.begin() as conn:
            conn.execute(__import__("sqlalchemy").text("SELECT pg_advisory_xact_lock(424243)"))
            rows = all_rows(conn, """SELECT * FROM stored_files
                                      WHERE removed_at IS NULL
                                        AND processing_status='Read'
                                      ORDER BY id""")
            ids = [row["id"] for row in rows if Processing.eligible(row)]
        for file_id in ids:
            try:
                with engine.begin() as conn:
                    row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
                    if row is None or row["processing_status"] != "Read" or not Processing.eligible(row):
                        continue
                    found = Processing.extract_file(conn, file_id)
                    files_processed += 1
                    fees_found += found
            except Exception as exc:
                failures += 1
                log.error("extract existing failed file_id=%s error=%s", file_id, type(exc).__name__)
        if files_processed == 0 and failures == 0:
            return {"files_processed": 0, "fees_found": 0, "failures": 0}
        with engine.begin() as conn:
            run(conn, """INSERT INTO extract_existing_runs (ran_at, files_processed, fees_found, failures)
                         VALUES (:t, :f, :e, :x)""",
                t=now(), f=files_processed, e=fees_found, x=failures)
            audit.record(conn, action="file.extract_existing", object_type="library", object_id="already-read",
                         actor=None, actor_email="system:extract-existing",
                         details={"files_processed": files_processed, "fees_found": fees_found,
                                  "failures": failures})
        log.warning("extract existing finished files_processed=%s fees_found=%s failures=%s",
                    files_processed, fees_found, failures)
        return {"files_processed": files_processed, "fees_found": fees_found, "failures": failures}


class ProcessingWorker:
    def __init__(self, app: Flask):
        self.app = app
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="cli-fb-reader", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                worked = Processing.process_one(self.app)
            except Exception as exc:
                log.error("reader loop error error=%s", type(exc).__name__)
                worked = False
            if not worked:
                self._stop.wait(0.2)
