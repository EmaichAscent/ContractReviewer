"""Document library rules (CLI Release 0B).

Uploads, classification, packages, clients, contract dates, the undated rule,
the older-than-5-years flag, and remove/restore. Views stay thin and call these
classes. Nothing here reads agreement text.
"""
from __future__ import annotations

from datetime import date, datetime

from flask import current_app

from . import audit
from .db import all_rows, one, run, scalar, tx
from .filekind import FileKind
from .storage import ObjectStore
from .timeutil import ET, as_utc, fmt_date, fmt_et_date, now, today_et
from .usstates import UsState


class Result:
    def __init__(self, ok: bool = False, message: str = "", status: int = 400,
                 confirm_message: str | None = None, confirm_files: list | None = None):
        self.ok = ok
        self.message = message
        self.status = status
        self.confirm_message = confirm_message
        self.confirm_files = confirm_files or []


class Calendar:
    @staticmethod
    def add_years(day: date, years: int) -> date:
        try:
            return day.replace(year=day.year + years)
        except ValueError:
            return day.replace(year=day.year + years, day=28)


class Classification:
    UNCLASSIFIED = "unclassified"
    CHOICES = (
        ("agreement", "Agreement"),
        ("template", "Template"),
        ("sample", "Sample"),
        ("draft", "Draft"),
        ("proposal", "Proposal"),
        ("scorecard", "Scorecard"),
        ("form", "Form"),
        ("other", "Other"),
    )
    LABELS = {key: label for key, label in CHOICES}
    LABELS[UNCLASSIFIED] = "Unclassified"
    MAX_FILES = 50
    MSG_INVALID = "Classification is not one of the eight choices"
    MSG_LIMIT = "A classification change can cover at most 50 files"

    @staticmethod
    def label(slug: str | None) -> str:
        return Classification.LABELS.get(slug or "", slug or "")

    @staticmethod
    def parse(value: str | None) -> str | None:
        """One of the eight choices. Unclassified is the default, not a choice."""
        raw = (value or "").strip()
        if raw in Classification.LABELS and raw != Classification.UNCLASSIFIED:
            return raw
        by_label = {label.casefold(): key for key, label in Classification.CHOICES}
        return by_label.get(raw.casefold())


class PackageRole:
    CHOICES = (
        ("exhibit", "Exhibit"),
        ("addendum", "Addendum"),
        ("fee_schedule", "Fee schedule / companion list"),
        ("amendment", "Amendment"),
    )
    LABELS = {key: label for key, label in CHOICES}
    MSG_NOT_AGREEMENT = "Only files classified as Agreement can be attached"
    MSG_ALREADY = "File is already attached to another agreement"
    MSG_ONE_LEVEL = "An attached file cannot have its own attachments"
    MSG_SELF = "A file cannot be attached to itself"

    @staticmethod
    def label(slug: str | None) -> str:
        return PackageRole.LABELS.get(slug or "", "")

    @staticmethod
    def parse(value: str | None) -> str | None:
        raw = (value or "").strip()
        if raw in PackageRole.LABELS:
            return raw
        by_label = {label.casefold(): key for key, label in PackageRole.CHOICES}
        return by_label.get(raw.casefold())


class CountingRules:
    """How a package counts. Release 1C reads this; 0B has no fee page.

    Removed files are left out. An attachment is not its own agreement.
    A main file classified Agreement counts as one agreement, including when
    it is undated and including when it is older than 5 years. The age flag
    never removes a package or a fee from counting.
    """

    UNDATED_REVIEW_WARNING = "This agreement has no date"  # shown by CLI-US-047 in Release 1C

    @staticmethod
    def counts_as_agreement(row: dict) -> bool:
        if row.get("removed_at") is not None:
            return False
        if row.get("attached_to") is not None:
            return False
        if row.get("duplicate_excluded"):
            return False
        return row.get("classification") == "agreement"


class ContractDate:
    TYPES = {"effective": "Effective date", "signing": "Signing date", "other": "Other"}
    MSG_REAL = "Not a real date"
    MSG_FUTURE = "Date is more than 1 year in the future"
    MSG_OLD = "Date is before 1990"
    MSG_ATTACHED = "An attached file uses the agreement contract date"
    FIRST_YEAR = 1990

    @staticmethod
    def type_label(slug: str | None) -> str:
        return ContractDate.TYPES.get(slug or "", "")

    @staticmethod
    def parse(precision: str | None, raw_date: str | None, raw_year: str | None,
              date_type: str | None, today: date) -> tuple[dict | None, str | None]:
        kind = (date_type or "").strip().lower()
        if kind not in ContractDate.TYPES:
            return None, "Choose a date type"
        which = (precision or "").strip().lower()
        if which == "year":
            year_text = (raw_year or "").strip()
            if not year_text:
                return None, "Enter a date"
            if not (len(year_text) == 4 and year_text.isdigit()):
                return None, ContractDate.MSG_REAL
            year = int(year_text)
            if year < ContractDate.FIRST_YEAR:
                return None, ContractDate.MSG_OLD
            representative = date(year, 12, 31)
            if representative > Calendar.add_years(today, 1):
                return None, ContractDate.MSG_FUTURE
            return {"precision": "year", "year": year, "full": None, "date_type": kind}, None
        if which != "full":
            return None, "Enter a date"
        text = (raw_date or "").strip()
        if not text:
            return None, "Enter a date"
        try:
            full = date.fromisoformat(text)
        except ValueError:
            return None, ContractDate.MSG_REAL
        if full < date(ContractDate.FIRST_YEAR, 1, 1):
            return None, ContractDate.MSG_OLD
        if full > Calendar.add_years(today, 1):
            return None, ContractDate.MSG_FUTURE
        return {"precision": "full", "year": full.year, "full": full, "date_type": kind}, None

    @staticmethod
    def display(precision: str | None, year, full) -> tuple[str, bool]:
        """Returns (label, year_only). No date is Undated (CLI-US-016)."""
        if precision == "full" and full:
            return fmt_date(full), False
        if precision == "year" and year:
            return str(year), True
        return "Undated", False

    @staticmethod
    def snapshot(row: dict) -> dict:
        label, year_only = ContractDate.display(row.get("contract_precision"), row.get("contract_year"),
                                                row.get("contract_date"))
        if row.get("contract_precision") == "full" and row.get("contract_date"):
            iso = row["contract_date"].isoformat()
        elif row.get("contract_precision") == "year" and row.get("contract_year"):
            iso = str(row["contract_year"])
        else:
            iso = ""
            label = ""
        return {
            "date": label,
            "iso": iso,
            "date_type": ContractDate.type_label(row.get("contract_date_type")),
            "year_only": year_only if iso else False,
        }


class AgeFlag:
    OLDER = "older"
    NO = "no"
    UNKNOWN = "unknown"
    LABEL = {OLDER: "Older than 5 years", NO: "No", UNKNOWN: "Date unknown"}

    @staticmethod
    def value(precision: str | None, year, full, today: date) -> str:
        """Flagged when the contract date plus 5 years is before today.

        Exactly 5 years is not older. A year-only date counts as Dec 31 of that year.
        No date is unknown: not Yes and not No (CLI-US-016).
        """
        if precision == "full" and full:
            representative = full
        elif precision == "year" and year:
            representative = date(int(year), 12, 31)
        else:
            return AgeFlag.UNKNOWN
        if Calendar.add_years(representative, 5) < today:
            return AgeFlag.OLDER
        return AgeFlag.NO

    @staticmethod
    def label(slug: str | None) -> str:
        return AgeFlag.LABEL.get(slug or "", AgeFlag.LABEL[AgeFlag.UNKNOWN])


class AgeFlagJob:
    """Monthly refresh of the older-than-5-years flag.

    Andrea, Dec 15, 2026: refresh monthly, not nightly. The job runs at 00:05 ET
    on the 1st. Packages whose contract date crossed the 5-year line since the
    last run are flagged. Editing a contract date still updates that file at once
    (CLI-US-017 AC4) and does not wait for this job.

    This class is the job. It is not installed on Railway and it changes no
    environment setting. An operator runs `manage.py recalculate-age-flags`.
    """

    SCHEDULE = "00:05 ET on the 1st"

    @staticmethod
    def is_scheduled_moment(moment: datetime) -> bool:
        local = as_utc(moment).astimezone(ET)
        return local.day == 1 and local.hour == 0 and local.minute == 5

    @staticmethod
    def run(conn, as_of: datetime) -> dict:
        from .timeutil import ET

        today = as_utc(as_of).astimezone(ET).date()
        rows = all_rows(conn, """SELECT id, contract_precision, contract_year, contract_date, age_flag
                                   FROM stored_files WHERE attached_to IS NULL ORDER BY id""")
        newly = []
        for row in rows:
            new = AgeFlag.value(row["contract_precision"], row["contract_year"], row["contract_date"], today)
            if new == AgeFlag.OLDER and row["age_flag"] != AgeFlag.OLDER:
                newly.append(row["id"])
            if new != row["age_flag"]:
                run(conn, "UPDATE stored_files SET age_flag=:f WHERE id=:id", f=new, id=row["id"])
        run(conn, """UPDATE stored_files AS child SET age_flag = parent.age_flag
                       FROM stored_files AS parent
                      WHERE child.attached_to = parent.id AND child.age_flag IS DISTINCT FROM parent.age_flag""")
        run_id = one(conn, """INSERT INTO age_flag_runs (ran_at, as_of_date, newly_flagged)
                               VALUES (:t, :d, :n) RETURNING id""",
                     t=as_utc(as_of), d=today, n=len(newly))["id"]
        audit.record(conn, action="file.age_flag_refresh", object_type="age_flag_run", object_id=run_id,
                     actor=None, actor_email="system:monthly-age-flag",
                     details={"as_of_date": today.isoformat(), "newly_flagged": len(newly), "file_ids": newly,
                              "schedule": AgeFlagJob.SCHEDULE})
        return {"newly_flagged": newly, "as_of": today, "run_id": run_id}


class ClientDirectory:
    NAME_LIMIT = 100
    MSG_NAME = "Enter a client name"
    MSG_NAME_LIMIT = "Client name must be 100 characters or less"
    MSG_CITY = "Enter a city"
    MSG_STATE = "Enter a state"
    MSG_CITY_LIMIT = "City must be 100 characters or less"
    MSG_TAKEN = "A client with that name already exists"

    @staticmethod
    def normalize(name: str) -> str:
        return " ".join((name or "").split()).casefold()

    @staticmethod
    def display(name: str) -> str:
        return " ".join((name or "").split())

    @staticmethod
    def list_all(conn):
        return all_rows(conn, "SELECT id, name, city, state FROM clients ORDER BY name_norm, id")

    @staticmethod
    def get(conn, client_id: int):
        return one(conn, "SELECT * FROM clients WHERE id=:id", id=client_id)

    @staticmethod
    def _city_state(city: str | None, state: str | None) -> tuple[str | None, str | None, str | None]:
        city_text = " ".join((city or "").split())
        state_text = (state or "").strip().upper()
        if not city_text:
            return None, None, ClientDirectory.MSG_CITY
        if len(city_text) > ClientDirectory.NAME_LIMIT:
            return None, None, ClientDirectory.MSG_CITY_LIMIT
        if not UsState.valid(state_text):
            return None, None, ClientDirectory.MSG_STATE
        return city_text, state_text, None

    @staticmethod
    def _name_problem(name: str | None) -> tuple[str, str, str | None]:
        shown = ClientDirectory.display(name or "")
        if not shown:
            return "", "", ClientDirectory.MSG_NAME
        if len(shown) > ClientDirectory.NAME_LIMIT:
            return "", "", ClientDirectory.MSG_NAME_LIMIT
        return shown, ClientDirectory.normalize(shown), None

    @staticmethod
    def create_or_match(conn, name: str | None, city: str | None, state: str | None, actor: dict):
        """Return (client, error). A matching name is reused and is not a second client.

        City and state are required only when the name is new. A match does not
        change the existing client's address (a Reviewer can create, not edit).
        """
        shown, norm, problem = ClientDirectory._name_problem(name)
        if problem:
            return None, problem
        found = one(conn, "SELECT * FROM clients WHERE name_norm=:n", n=norm)
        if found:
            return found, None
        city_text, state_text, problem = ClientDirectory._city_state(city, state)
        if problem:
            return None, problem
        row = one(conn, """INSERT INTO clients (name, name_norm, city, state, created_at, created_by, updated_at, updated_by)
                           VALUES (:name, :norm, :city, :state, :t, :u, :t, :u) RETURNING *""",
                  name=shown, norm=norm, city=city_text, state=state_text, t=now(), u=actor["id"])
        audit.record(conn, action="client.create", object_type="client", object_id=row["id"], actor=actor,
                     new={"name": shown, "city": city_text, "state": state_text})
        return row, None

    @staticmethod
    def update(conn, client_id: int, name: str | None, city: str | None, state: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM clients WHERE id=:id FOR UPDATE", id=client_id)
        if row is None:
            return Result(False, "Client not found", 404)
        shown, norm, problem = ClientDirectory._name_problem(name)
        if problem:
            return Result(False, problem)
        city_text, state_text, problem = ClientDirectory._city_state(city, state)
        if problem:
            return Result(False, problem)
        taken = one(conn, "SELECT id FROM clients WHERE name_norm=:n AND id<>:id", n=norm, id=client_id)
        if taken:
            return Result(False, ClientDirectory.MSG_TAKEN)
        if (row["name"], row["city"], row["state"]) == (shown, city_text, state_text):
            return Result(True, "Saved")
        run(conn, """UPDATE clients SET name=:name, name_norm=:norm, city=:city, state=:state, updated_at=:t, updated_by=:u
                      WHERE id=:id""",
            name=shown, norm=norm, city=city_text, state=state_text, t=now(), u=actor["id"], id=client_id)
        audit.record(conn, action="client.update", object_type="client", object_id=client_id, actor=actor,
                     old={"name": row["name"], "city": row["city"], "state": row["state"]},
                     new={"name": shown, "city": city_text, "state": state_text})
        return Result(True, "Saved")


class ActiveChecksum:
    """The one active file for a checksum. Upload and restore take the same lock
    so two requests cannot both make a copy active."""

    @staticmethod
    def lock(conn, sha256: str) -> None:
        run(conn, "SELECT pg_advisory_xact_lock(:k)", k=int(sha256[:15], 16))

    @staticmethod
    def find_active(conn, sha256: str):
        return one(conn, """SELECT id, original_name, uploaded_at FROM stored_files
                            WHERE sha256=:h AND removed_at IS NULL
                            ORDER BY id
                            LIMIT 1
                            FOR UPDATE""", h=sha256)


class UploadService:
    MAX_FILES = 50

    @staticmethod
    def clean_name(name: str | None) -> str:
        text = (name or "").replace("\\", "/").replace("\x00", "").split("/")[-1].strip()
        return text[:255]

    @staticmethod
    def summary(results: list[dict]) -> str:
        stored = sum(1 for row in results if row["outcome"] == "stored")
        return f"{len(results)} selected: {stored} stored, {len(results) - stored} refused"

    @staticmethod
    def store_one(stream, name: str | None, actor: dict, content_type: str | None = None) -> dict:
        settings = current_app.config["SETTINGS"]
        root = current_app.extensions["feebench_storage"]
        max_bytes = settings.max_upload_mb * 1024 * 1024
        clean = UploadService.clean_name(name)
        if not clean:
            return _refused(name or "", "Choose a file to upload.")
        written = ObjectStore.write(root, stream, max_bytes)
        if written.error == "interrupted":
            return _refused(clean, FileKind.MSG_FAILED)
        if written.error == "empty":
            return _refused(clean, FileKind.MSG_EMPTY)
        if written.error == "too_large":
            return _refused(clean, FileKind.size_message(settings.max_upload_mb))
        path = ObjectStore.incoming_path(root, written.key)
        problem = FileKind.problem(clean, path, written.size, max_bytes)
        if problem:
            ObjectStore.discard(root, written.key)
            return _refused(clean, problem)
        try:
            with tx() as conn:
                ActiveChecksum.lock(conn, written.sha256)
                duplicate = ActiveChecksum.find_active(conn, written.sha256)
                if duplicate:
                    ObjectStore.discard(root, written.key)
                    audit.record(conn, action="file.duplicate_refused", object_type="file",
                                 object_id=duplicate["id"], actor=actor,
                                 details={"uploaded_name": clean, "matched_file_id": duplicate["id"],
                                          "matched_file_name": duplicate["original_name"], "sha256": written.sha256})
                    return _duplicate(clean, duplicate)
                ObjectStore.publish(root, written.key)
                try:
                    row = one(conn, """INSERT INTO stored_files
                                         (original_name, content_type, size_bytes, sha256, storage_key,
                                          uploaded_by, uploaded_at, classification, age_flag)
                                       VALUES (:n, :c, :s, :h, :k, :u, :t, 'unclassified', 'unknown')
                                       RETURNING id""",
                              n=clean, c=(content_type or "application/octet-stream")[:255], s=written.size,
                              h=written.sha256, k=written.key, u=actor["id"], t=now())
                    audit.record(conn, action="file.upload", object_type="file", object_id=row["id"], actor=actor,
                                 new={"name": clean, "size_bytes": written.size, "sha256": written.sha256})
                    from .processing import Processing
                    from .duplicates import NearDuplicates
                    Processing.queue_upload(conn, row["id"])
                    NearDuplicates.refresh_file(conn, row["id"])
                except Exception:
                    ObjectStore.discard(root, written.key)
                    raise
        except Exception:
            ObjectStore.discard(root, written.key)
            raise
        return {"outcome": "stored", "name": clean, "message": "Stored", "file_id": row["id"],
                "duplicate_of_url": None, "duplicate_of_name": None, "duplicate_uploaded": None,
                "status": "Uploaded"}


def _refused(name: str, message: str) -> dict:
    return {"outcome": "refused", "name": name, "message": message, "file_id": None,
            "duplicate_of_url": None, "duplicate_of_name": None, "duplicate_uploaded": None, "status": None}


def _duplicate(name: str, existing: dict) -> dict:
    uploaded = fmt_et_date(existing["uploaded_at"])
    return {"outcome": "refused", "name": name,
            "message": f"Duplicate of {existing['original_name']}, uploaded {uploaded}",
            "file_id": None, "duplicate_of_url": f"/files/{existing['id']}",
            "duplicate_of_name": existing["original_name"], "duplicate_uploaded": uploaded, "status": None}


class LibraryFiles:
    @staticmethod
    def _lock(conn, file_id: int):
        return one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)

    @staticmethod
    def set_client(conn, file_id: int, client_id: str | None, new_name: str | None,
                   city: str | None, state: str | None, actor: dict) -> Result:
        row = LibraryFiles._lock(conn, file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if row["attached_to"] is not None:
            return Result(False, "An attached file uses the agreement client")
        if row["removed_at"] is not None:
            return Result(False, "File is removed")
        chosen = (client_id or "").strip()
        if chosen:
            if not chosen.isdigit():
                return Result(False, "Choose a client")
            client = ClientDirectory.get(conn, int(chosen))
            if client is None:
                return Result(False, "Choose a client")
        else:
            client, problem = ClientDirectory.create_or_match(conn, new_name, city, state, actor)
            if problem:
                return Result(False, problem)
        if row["client_id"] == client["id"]:
            return Result(True, "Saved")
        previous = ClientDirectory.get(conn, row["client_id"]) if row["client_id"] else None
        run(conn, "UPDATE stored_files SET client_id=:c WHERE id=:id", c=client["id"], id=file_id)
        audit.record(conn, action="file.client", object_type="file", object_id=file_id, actor=actor,
                     old={"client_id": row["client_id"], "name": previous["name"] if previous else ""},
                     new={"client_id": client["id"], "name": client["name"]})
        from .duplicates import NearDuplicates
        NearDuplicates.refresh_with_attachments(conn, file_id)
        return Result(True, "Saved")

    @staticmethod
    def set_contract_date(conn, file_id: int, precision: str | None, raw_date: str | None,
                          raw_year: str | None, date_type: str | None, actor: dict) -> Result:
        row = LibraryFiles._lock(conn, file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if row["attached_to"] is not None:
            return Result(False, ContractDate.MSG_ATTACHED)
        if row["removed_at"] is not None:
            return Result(False, "File is removed")
        parsed, problem = ContractDate.parse(precision, raw_date, raw_year, date_type, today_et())
        if problem:
            return Result(False, problem)
        flag = AgeFlag.value(parsed["precision"], parsed["year"], parsed["full"], today_et())
        old = ContractDate.snapshot(row)
        run(conn, """UPDATE stored_files
                        SET contract_precision=:p, contract_year=:y, contract_date=:d, contract_date_type=:t,
                            age_flag=:f
                      WHERE id=:id""",
            p=parsed["precision"], y=parsed["year"], d=parsed["full"], t=parsed["date_type"], f=flag, id=file_id)
        fresh = dict(row)
        fresh.update(contract_precision=parsed["precision"], contract_year=parsed["year"],
                     contract_date=parsed["full"], contract_date_type=parsed["date_type"])
        audit.record(conn, action="file.contract_date", object_type="file", object_id=file_id, actor=actor,
                     old=old, new=ContractDate.snapshot(fresh))
        return Result(True, "Saved")

    @staticmethod
    def classify(conn, file_ids, raw_value: str | None, confirm: str | None, actor: dict) -> Result:
        ids = []
        for item in file_ids:
            try:
                number = int(item)
            except (TypeError, ValueError):
                return Result(False, "File not found", 404)
            if number not in ids:
                ids.append(number)
        if not ids:
            return Result(False, "Choose a file", 400)
        if len(ids) > Classification.MAX_FILES:
            return Result(False, Classification.MSG_LIMIT, 400)
        slug = Classification.parse(raw_value)
        if slug is None:
            return Result(False, Classification.MSG_INVALID, 400)
        rows = []
        for file_id in ids:
            row = LibraryFiles._lock(conn, file_id)
            if row is None:
                return Result(False, "File not found", 404)
            rows.append(row)
        if slug != "agreement" and confirm != "yes":
            names = []
            for row in rows:
                if row["classification"] == "agreement" and row["attached_to"] is None and row["removed_at"] is None:
                    kids = all_rows(conn, """SELECT original_name FROM stored_files
                                              WHERE attached_to=:id AND removed_at IS NULL ORDER BY id""", id=row["id"])
                    names.extend(kid["original_name"] for kid in kids)
            if names:
                message = "1 attached file will stop counting" if len(names) == 1 else (
                    f"{len(names)} attached files will stop counting")
                return Result(confirm_message=message, confirm_files=names, status=200)
        for row in rows:
            if row["classification"] == slug:
                continue
            run(conn, "UPDATE stored_files SET classification=:c WHERE id=:id", c=slug, id=row["id"])
            audit.record(conn, action="file.classify", object_type="file", object_id=row["id"], actor=actor,
                         old={"classification": Classification.label(row["classification"])},
                         new={"classification": Classification.label(slug)})
            from .processing import Processing
            Processing.after_classify(conn, row["id"])
        return Result(True, "Saved")

    @staticmethod
    def attach(conn, file_id: int, main_id: str | None, role_raw: str | None, actor: dict) -> Result:
        role = PackageRole.parse(role_raw)
        if role is None:
            return Result(False, "Choose a role")
        try:
            parent_id = int(main_id)
        except (TypeError, ValueError):
            return Result(False, "Choose an agreement")
        if parent_id == file_id:
            return Result(False, PackageRole.MSG_SELF)
        child = LibraryFiles._lock(conn, file_id)
        parent = LibraryFiles._lock(conn, parent_id)
        if child is None or parent is None:
            return Result(False, "Choose an agreement", 404)
        if child["removed_at"] is not None or parent["removed_at"] is not None:
            return Result(False, "Choose an agreement")
        if child["classification"] != "agreement":
            return Result(False, PackageRole.MSG_NOT_AGREEMENT)
        if parent["classification"] != "agreement" or parent["attached_to"] is not None:
            if parent["attached_to"] is not None:
                return Result(False, PackageRole.MSG_ONE_LEVEL)
            return Result(False, "Choose an agreement")
        if child["attached_to"] is not None:
            return Result(False, PackageRole.MSG_ALREADY)
        own_kids = scalar(conn, "SELECT count(*) FROM stored_files WHERE attached_to=:id", id=file_id)
        if own_kids:
            return Result(False, PackageRole.MSG_ONE_LEVEL)
        run(conn, """UPDATE stored_files
                        SET attached_to=:p, package_role=:r, client_id=NULL,
                            contract_date=NULL, contract_year=NULL, contract_precision=NULL, contract_date_type=NULL,
                            age_flag=:f
                      WHERE id=:id""",
            p=parent_id, r=role, f=parent["age_flag"], id=file_id)
        audit.record(conn, action="file.attach", object_type="file", object_id=file_id, actor=actor,
                     old={"attached_to": None, "role": ""},
                     new={"attached_to": parent_id, "role": PackageRole.label(role), "agreement": parent["original_name"]})
        from .duplicates import NearDuplicates
        NearDuplicates.refresh_file(conn, file_id)
        return Result(True, "Saved")

    @staticmethod
    def detach(conn, file_id: int, actor: dict) -> Result:
        child = LibraryFiles._lock(conn, file_id)
        if child is None:
            return Result(False, "File not found", 404)
        if child["attached_to"] is None:
            return Result(False, "File is not attached")
        parent = one(conn, "SELECT * FROM stored_files WHERE id=:id", id=child["attached_to"])
        run(conn, """UPDATE stored_files
                        SET attached_to=NULL, package_role=NULL, client_id=:c,
                            contract_date=:d, contract_year=:y, contract_precision=:p, contract_date_type=:t,
                            age_flag=:f
                      WHERE id=:id""",
            c=parent["client_id"] if parent else None, d=parent["contract_date"] if parent else None,
            y=parent["contract_year"] if parent else None, p=parent["contract_precision"] if parent else None,
            t=parent["contract_date_type"] if parent else None, f=parent["age_flag"] if parent else "unknown",
            id=file_id)
        audit.record(conn, action="file.detach", object_type="file", object_id=file_id, actor=actor,
                     old={"attached_to": child["attached_to"], "role": PackageRole.label(child["package_role"])},
                     new={"attached_to": None, "role": ""})
        from .duplicates import NearDuplicates
        NearDuplicates.refresh_file(conn, file_id)
        return Result(True, "Saved")

    @staticmethod
    def remove(conn, file_id: int, reason: str | None, confirm: str | None, actor: dict) -> Result:
        text = " ".join((reason or "").split())
        if not text:
            return Result(False, "Enter a reason")
        if len(text) > 1000:
            return Result(False, "Reason must be 1000 characters or less")
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id AND removed_at IS NULL FOR UPDATE", id=file_id)
        if row is None:
            existing = one(conn, "SELECT id FROM stored_files WHERE id=:id", id=file_id)
            if existing is None:
                return Result(False, "File not found", 404)
            return Result(False, "File is already removed")
        kids = []
        if row["attached_to"] is None:
            kids = all_rows(conn, """SELECT * FROM stored_files
                                      WHERE attached_to=:id AND removed_at IS NULL ORDER BY id FOR UPDATE""", id=file_id)
        if kids and confirm != "yes":
            noun = "attached file" if len(kids) == 1 else "attached files"
            return Result(confirm_message=f"Remove this file and the {len(kids)} {noun}?",
                          confirm_files=[kid["original_name"] for kid in kids], status=200)
        moment = now()
        for target in [row, *kids]:
            run(conn, """UPDATE stored_files SET removed_at=:t, removed_by=:u, removed_reason=:r WHERE id=:id""",
                t=moment, u=actor["id"], r=text, id=target["id"])
            audit.record(conn, action="file.remove", object_type="file", object_id=target["id"], actor=actor,
                         old={"removed": False}, new={"removed": True},
                         details={"name": target["original_name"], "reason": text})
        if kids:
            message = f"{row['original_name']} and {len(kids)} attached files were removed from the library."
        else:
            message = f"{row['original_name']} was removed from the library."
        return Result(True, message)

    @staticmethod
    def restore(conn, file_id: int, actor: dict) -> Result:
        row = LibraryFiles._lock(conn, file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if row["removed_at"] is None:
            return Result(False, "File is not removed")
        ActiveChecksum.lock(conn, row["sha256"])
        active = ActiveChecksum.find_active(conn, row["sha256"])
        if active is not None:
            audit.record(conn, action="file.duplicate_refused", object_type="file", object_id=active["id"],
                         actor=actor,
                         details={"uploaded_name": row["original_name"], "matched_file_id": active["id"],
                                  "matched_file_name": active["original_name"], "sha256": row["sha256"]})
            return Result(False,
                          f"This file is already in the library as {active['original_name']}. Restore cancelled.")
        run(conn, """UPDATE stored_files SET removed_at=NULL, removed_by=NULL, removed_reason=NULL WHERE id=:id""",
            id=file_id)
        audit.record(conn, action="file.restore", object_type="file", object_id=file_id, actor=actor,
                     old={"removed": True}, new={"removed": False}, details={"name": row["original_name"]})
        return Result(True, f"{row['original_name']} was restored to the library.")


class LibraryCatalog:
    PAGE_SIZE = 50
    BASE = """
        SELECT f.id, f.original_name, f.size_bytes, f.sha256, f.uploaded_at, f.removed_at,
               f.classification, f.attached_to, f.package_role, f.age_flag,
               f.processing_status, f.failure_reason, f.contains_tracked_changes, f.hidden_sheet_notes,
               f.fee_count, f.duplicate_excluded, f.suggested_classification, f.suggestion_reason,
               f.suggested_dates, f.date_suggestion_ignored,
               f.contract_date, f.contract_year, f.contract_precision, f.contract_date_type, f.client_id,
               u.email AS uploaded_by_email,
               p.original_name AS parent_name, p.classification AS parent_classification,
               p.age_flag AS parent_age_flag, p.contract_date AS parent_contract_date,
               p.contract_year AS parent_contract_year, p.contract_precision AS parent_contract_precision,
               p.contract_date_type AS parent_contract_date_type, p.removed_at AS parent_removed_at,
               c.id AS eff_client_id, c.name AS client_name, c.city, c.state
          FROM stored_files f
          JOIN users u ON u.id = f.uploaded_by
          LEFT JOIN stored_files p ON p.id = f.attached_to
          LEFT JOIN clients c ON c.id = CASE WHEN f.attached_to IS NOT NULL THEN p.client_id ELSE f.client_id END
    """

    @staticmethod
    def filters(args) -> dict:
        def text(key):
            value = args.get(key, "")
            return value.strip() if isinstance(value, str) else ""

        try:
            page = max(1, int(text("page") or "1"))
        except ValueError:
            page = 1
        status = text("status") or "uploaded"
        if status not in ("uploaded", "removed"):
            status = "uploaded"
        older = text("older")
        if older not in ("", "older", "no", "unknown"):
            older = ""
        classification = text("classification")
        if classification and classification not in Classification.LABELS:
            classification = ""
        return {
            "q": text("q"),
            "classification": classification,
            "status": status,
            "state": text("state").upper(),
            "older": older,
            "client": text("client"),
            "needs_date": text("needs_date") == "1",
            "page": page,
        }

    @staticmethod
    def _where(filters: dict, *, roots_only: bool) -> tuple[str, dict]:
        removed = filters["status"] == "removed"
        clauses = ["f.removed_at IS NOT NULL" if removed else "f.removed_at IS NULL"]
        params: dict = {}
        if roots_only:
            if removed:
                clauses.append("(f.attached_to IS NULL OR p.id IS NULL OR p.removed_at IS NULL)")
            else:
                clauses.append("(f.attached_to IS NULL OR p.id IS NULL OR p.removed_at IS NOT NULL)")
        if filters["q"]:
            clauses.append("strpos(lower(f.original_name), lower(:q)) > 0")
            params["q"] = filters["q"]
        if filters["classification"]:
            clauses.append("f.classification = :classification")
            params["classification"] = filters["classification"]
        if filters["state"]:
            clauses.append("c.state = :state")
            params["state"] = filters["state"]
        if filters["older"]:
            clauses.append("(CASE WHEN f.attached_to IS NOT NULL THEN p.age_flag ELSE f.age_flag END) = :older")
            params["older"] = filters["older"]
        if filters["client"]:
            if filters["client"].isdigit():
                clauses.append("(CASE WHEN f.attached_to IS NOT NULL THEN p.client_id ELSE f.client_id END) = :client_id")
                params["client_id"] = int(filters["client"])
            else:
                clauses.append("FALSE")
        if filters["needs_date"]:
            clauses.append("(CASE WHEN f.attached_to IS NOT NULL THEN p.contract_year ELSE f.contract_year END) IS NULL")
        return " AND ".join(clauses), params

    @staticmethod
    def _rows(conn, where: str, params: dict, limit: int | None, offset: int):
        sql = LibraryCatalog.BASE + " WHERE " + where + " ORDER BY f.uploaded_at DESC, f.id DESC"
        bound = dict(params)
        if limit is not None:
            sql += " LIMIT :lim OFFSET :off"
            bound["lim"] = limit
            bound["off"] = offset
        return all_rows(conn, sql, **bound)

    @staticmethod
    def _count(conn, where: str, params: dict) -> int:
        return scalar(conn, f"SELECT count(*) FROM ({LibraryCatalog.BASE} WHERE {where}) counted", **params)

    @staticmethod
    def present(row: dict, *, indent: bool) -> dict:
        use_parent = row["attached_to"] is not None
        precision = row["parent_contract_precision"] if use_parent else row["contract_precision"]
        year = row["parent_contract_year"] if use_parent else row["contract_year"]
        full = row["parent_contract_date"] if use_parent else row["contract_date"]
        date_type = row["parent_contract_date_type"] if use_parent else row["contract_date_type"]
        age = (row["parent_age_flag"] if use_parent else row["age_flag"]) or AgeFlag.UNKNOWN
        label, year_only = ContractDate.display(precision, year, full)
        parent_class = row.get("parent_classification")
        not_counted = (row["classification"] != "agreement" or (use_parent and parent_class not in (None, "agreement"))
                       or bool(row.get("duplicate_excluded")))
        return {
            "id": row["id"],
            "original_name": row["original_name"],
            "size_bytes": row["size_bytes"],
            "sha256": row["sha256"],
            "uploaded_at": row["uploaded_at"],
            "uploaded_by_email": row["uploaded_by_email"],
            "classification": row["classification"],
            "classification_label": Classification.label(row["classification"]),
            "not_counted": not_counted,
            "counts_as_agreement": CountingRules.counts_as_agreement(row),
            "client_name": row["client_name"] or "",
            "client_id": row["eff_client_id"],
            "state": row["state"] or "",
            "city": row["city"] or "",
            "needs_client": row["eff_client_id"] is None,
            "contract_label": label,
            "year_only": year_only,
            "date_type_label": ContractDate.type_label(date_type),
            "date_type": date_type or "",
            "age_label": AgeFlag.label(age),
            "age_flag": age,
            "status": "Removed" if row["removed_at"] else "Uploaded",
            "processing_status": row.get("processing_status") or "Uploaded",
            "processing_label": LibraryCatalog._processing_label(row),
            "fee_count": row.get("fee_count") or 0,
            "duplicate_excluded": bool(row.get("duplicate_excluded")),
            "suggested_classification": row.get("suggested_classification"),
            "suggestion_reason": row.get("suggestion_reason") or "",
            "suggested_dates": LibraryCatalog._dates(row.get("suggested_dates")),
            "date_suggestion_ignored": bool(row.get("date_suggestion_ignored")),
            "failure_reason": row.get("failure_reason"),
            "contains_tracked_changes": bool(row.get("contains_tracked_changes")),
            "hidden_sheet_notes": row.get("hidden_sheet_notes") or "",
            "removed": row["removed_at"] is not None,
            "indent": indent,
            "role_label": PackageRole.label(row["package_role"]),
            "package_role": row["package_role"],
            "attached_to": row["attached_to"],
            "parent_name": row.get("parent_name") or "",
            "is_attachment": use_parent,
            "excluded_label": "Excluded as duplicate" if row.get("duplicate_excluded") else "",
            "duplicate_flags": [],
        }

    @staticmethod
    def _processing_label(row: dict) -> str:
        from .processing import Processing
        return Processing.display(row)

    @staticmethod
    def _dates(value):
        if not value:
            return []
        if isinstance(value, str):
            import json
            return json.loads(value)
        return value

    @staticmethod
    def page(conn, args) -> dict:
        filters = LibraryCatalog.filters(args)
        flat = bool(filters["q"] or filters["classification"])
        where, params = LibraryCatalog._where(filters, roots_only=not flat)
        total = LibraryCatalog._count(conn, where, params)
        offset = (filters["page"] - 1) * LibraryCatalog.PAGE_SIZE
        roots = LibraryCatalog._rows(conn, where, params, LibraryCatalog.PAGE_SIZE, offset)
        rows = []
        if flat:
            by_id = {row["id"]: row for row in roots}
            grouped: dict[int, list] = {}
            tops = []
            for row in roots:
                parent_id = row["attached_to"]
                if parent_id and parent_id in by_id:
                    grouped.setdefault(parent_id, []).append(row)
                else:
                    tops.append(row)
            for row in tops:
                rows.append(LibraryCatalog.present(row, indent=row["attached_to"] is not None))
                for kid in grouped.get(row["id"], []):
                    rows.append(LibraryCatalog.present(kid, indent=True))
        else:
            ids = [row["id"] for row in roots]
            grouped: dict[int, list] = {}
            if ids:
                marks = ", ".join(f":k{i}" for i in range(len(ids)))
                bound = {f"k{i}": value for i, value in enumerate(ids)}
                removed_sql = "f.removed_at IS NOT NULL" if filters["status"] == "removed" else "f.removed_at IS NULL"
                kids = all_rows(conn, LibraryCatalog.BASE + f" WHERE f.attached_to IN ({marks}) AND {removed_sql} ORDER BY f.id",
                                **bound)
                for kid in kids:
                    grouped.setdefault(kid["attached_to"], []).append(kid)
            for row in roots:
                rows.append(LibraryCatalog.present(row, indent=False))
                for kid in grouped.get(row["id"], []):
                    rows.append(LibraryCatalog.present(kid, indent=True))
        pages = max(1, (total + LibraryCatalog.PAGE_SIZE - 1) // LibraryCatalog.PAGE_SIZE) if total else 1
        filtered = bool(filters["q"] or filters["classification"] or filters["state"] or filters["older"]
                        or filters["client"] or filters["needs_date"] or filters["status"] == "removed")
        return {"rows": rows, "total": total, "page": filters["page"], "pages": pages,
                "filters": filters, "filtered": filtered}

    @staticmethod
    def one(conn, file_id: int):
        row = one(conn, LibraryCatalog.BASE + " WHERE f.id=:id", id=file_id)
        if row is None:
            return None
        item = LibraryCatalog.present(row, indent=row["attached_to"] is not None)
        item["attachments"] = []
        if row["attached_to"] is None:
            kids = all_rows(conn, LibraryCatalog.BASE + " WHERE f.attached_to=:id ORDER BY f.id", id=file_id)
            item["attachments"] = [LibraryCatalog.present(kid, indent=True) for kid in kids]
        active = row["removed_at"] is None
        item["show_attach"] = active and row["attached_to"] is None and not item["attachments"]
        item["show_detach"] = active and row["attached_to"] is not None
        item["show_client_form"] = active and row["attached_to"] is None
        item["show_date_form"] = active and row["attached_to"] is None
        item["show_classify"] = active
        item["show_remove"] = active
        item["show_restore"] = not active
        item["show_download"] = active
        item["show_retry"] = active and item.get("processing_status") == "Failed"
        item["show_text"] = active and item.get("processing_status") in (
            "Read", "Extracting", "Extracted", "Not applicable")
        return item

    @staticmethod
    def active_files(conn):
        """Shape used by the Release 0A file list API."""
        return all_rows(conn, """SELECT f.id, f.original_name, f.size_bytes, f.uploaded_at, u.email AS uploaded_by_email
                                   FROM stored_files f JOIN users u ON u.id = f.uploaded_by
                                  WHERE f.removed_at IS NULL
                                  ORDER BY f.uploaded_at DESC, f.id DESC""")

