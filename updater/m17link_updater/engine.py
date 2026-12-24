# SPDX-License-Identifier: MIT
"""The update job (fp31.update v1), for Windows and for the Pi.

    CREATED -> FETCHED -> VALIDATED -> AUTHORIZED -> LEASED -> WAIT_POWER -> IDENTIFIED -> BACKED_UP
            -> WRITING -> VERIFYING -> WAIT_RESTART -> CHECKING -> DONE

Identification, the look at what the radio holds, the write and the read-back are one power-on of one radio. So the power
prompt comes before IDENTIFIED (the order in UPDATE_ARCHITECTURE.md puts it after BACKED_UP): a radio swapped on the same
cable would have to lose power, and that ends the session.

Kinds: update (any authorized artifact, older ones too), recover (after an interrupted or failed write), restore_stock,
config_backup (read only), identify (read only). The first installation over stock firmware is not here: it stays with the
FP3 kit and its front end.

A write ends DONE only when the bytes were read back, the operator said the radio started, and nothing it was then asked
contradicts that. Without an answer it ends UNKNOWN: the flash is verified, the radio is not. result["confirmation"] keeps
these apart. The gateway gets the cable back by itself only after DONE with a confirmed start, or when no boot-ROM session
was ever begun; otherwise it stays off the radio until the operator says the radio is normal (restore).
"""
import os
import shutil
import threading
import time
import uuid

from m17link import devlock

from . import device, layout, library, postcheck
from .errors import FAILED, NOT_STARTED, UNKNOWN, Cancelled, UpdateError
from .journal import TERMINAL, TOUCHED
from .tool import Session

KINDS = ("update", "recover", "restore_stock", "config_backup", "identify")
WRITES = ("update", "recover", "restore_stock")


class Job:
    def __init__(self, kind, device_id, port, sha=None):
        self.id = str(uuid.uuid4())
        self.kind, self.device_id, self.port, self.sha = kind, device_id, port, sha
        self.state, self.step, self.done, self.total = "CREATED", None, None, None
        self.user_action, self.error, self.result = None, None, {}
        self.verified, self.touched = False, False
        self.session_begun, self.lease = False, None
        self.lock = threading.Lock()
        self.cancel_flag, self.writing = threading.Event(), False
        self.restart_answer, self.restarted = None, threading.Event()

    def data(self):
        return {"kind": self.kind, "device_id": self.device_id, "artifact_sha256": self.sha, "state": self.state,
                "step": self.step, "done_bytes": self.done, "total_bytes": self.total, "user_action": self.user_action,
                "verified": self.verified, "touched": self.touched, "error": self.error, "result": self.result or None}


class Engine:
    def __init__(self, data_dir, tool, store, registry, journal, *, port_factory=None, leases=None, emit=None,
                 post_check=postcheck.kiss_info, power_wait_s=120, restart_wait_s=600, baud="off", wire_time=None):
        self.data_dir, self.tool, self.store, self.registry, self.journal = os.path.abspath(data_dir), tool, store, registry, journal
        self.port_factory = port_factory or tool.serial_port
        if leases is None:
            from .lease import LocalLease
            leases = LocalLease()
        self.leases, self.emit_cb, self.post_check = leases, emit, post_check
        self.power_wait_s, self.restart_wait_s, self.baud, self.wire_time = power_wait_s, restart_wait_s, baud, wire_time
        self.jobs = {}

    # ---- events ----------------------------------------------------------------------------------------
    def _emit(self, job, type_, journal=True):
        data = job.data()
        if journal:
            self.journal.append(job.id, type_, data)
        if self.emit_cb:
            try:
                self.emit_cb(type_, dict(data, job_id=job.id))
            except Exception:       # a broken display must never stop or change a write
                pass

    def _state(self, job, state, step=None, user_action=None):
        job.state, job.step, job.user_action, job.done, job.total = state, step, user_action, None, None
        job.touched = job.touched or state in TOUCHED
        self._emit(job, "update.state")

    def _progress(self, job, step):
        last = [0.0]

        def fn(done, total):
            job.step, job.done, job.total = step, done, total
            if done >= total or time.monotonic() - last[0] > 0.2:
                last[0] = time.monotonic()
                self._emit(job, "update.progress", journal=False)
        return fn

    # ---- control ---------------------------------------------------------------------------------------
    def create(self, kind, device_id, port, sha=None):
        if kind not in KINDS:
            raise UpdateError("bad_request", f"unknown kind {kind!r}")
        if kind == "update" and not sha:
            raise UpdateError("bad_request", "an update needs an artifact")
        self.registry.get(device_id)
        job = Job(kind, device_id, port, sha)
        self.jobs[job.id] = job
        self._emit(job, "update.state")
        return job

    def cancel(self, job_id):
        """Allowed until writing starts. Afterwards it is refused: a half-written application is worse than a whole one."""
        job = self.jobs.get(job_id)
        if job is None or job.state in TERMINAL:
            raise UpdateError("bad_request", "no running job with this id")
        with job.lock:
            if job.writing:
                raise UpdateError("cancel_refused_writing", "the radio is being written or verified; wait for the result")
            job.cancel_flag.set()

    def confirm_restarted(self, job_id, restarted=True):
        job = self.jobs.get(job_id)
        if job is None or job.state != "WAIT_RESTART":
            raise UpdateError("bad_request", "no job is waiting for a restart")
        job.restart_answer = bool(restarted)
        job.restarted.set()

    def recover_jobs(self):
        """After a crash or a restart of this process: name what was interrupted. Nothing is resumed or retried."""
        lock = devlock.DeviceLock(self.data_dir, "updater-engine", "updater-recovery")
        try:
            lock.acquire()
        except devlock.DeviceBusy:
            return []                       # an engine is running: its job is not interrupted
        try:
            out = []
            for s in self.journal.jobs():
                if s["state"] in TERMINAL:
                    continue
                maybe_written = s.get("touched")
                state = "UNKNOWN" if maybe_written else "ABORTED"
                error = UpdateError("interrupted", f"the updater stopped during {s['state']}",
                                    UNKNOWN if maybe_written else NOT_STARTED).as_dict()
                self.journal.append(s["job_id"], "update.failed", {
                    "kind": s.get("kind"), "device_id": s.get("device_id"), "state": state, "error": error,
                    "verified": s.get("verified", False), "touched": bool(maybe_written), "user_action": None})
                out.append(s["job_id"])
            return out
        finally:
            lock.release()

    # ---- the run -----------------------------------------------------------------------------------------
    def run(self, job):
        engine_lock = devlock.DeviceLock(self.data_dir, "updater-engine", "updater")
        try:
            engine_lock.acquire()
        except devlock.DeviceBusy as e:
            return self._fail(job, UpdateError("updater_busy", str(e)))
        session, end = None, None
        try:
            record = self.registry.get(job.device_id)
            man, app = self._prepare(job, record)
            job.lease = self.leases.acquire(job.port, f"firmware {job.kind}")
            if job.cancel_flag.is_set():
                raise Cancelled()
            self._state(job, "LEASED")
            port = self.port_factory(job.lease.port)
            try:
                session = Session(self.tool, port, cancelled=job.cancel_flag.is_set, baud=self.baud, wire_time=self.wire_time)
            except BaseException:
                getattr(port, "close", lambda: None)()
                raise
            self._state(job, "WAIT_POWER", user_action="power_on")
            job.session_begun = True            # from here the radio may be sitting in the RAM loader
            session.start(self.power_wait_s)
            self._state(job, "WAIT_POWER", "identify")
            crcs = self._identify(job, session, record)
            getattr(self, "_inspect" if job.kind == "identify" else "_" + job.kind)(job, session, record, crcs, man, app)
            session.close()                 # the port is closed before the radio is restarted
            stats, session = session.stats, None
            job.result["cable_bytes"] = stats["tx_bytes"] + stats["rx_bytes"]
            if job.kind in WRITES:
                self._finish_write(job, record, man)
            end = "DONE"
        except Cancelled:
            job.error = UpdateError("cancelled", "cancelled by the operator; the radio was not written").as_dict()
            end = "ABORTED"
        except UpdateError as e:
            end = self._classify(job, e)
        except Exception as e:              # a fault of this program: never taken for success
            end = self._classify(job, UpdateError("internal", f"{type(e).__name__}: {e}", UNKNOWN if job.writing else NOT_STARTED))
        finally:
            try:
                if session:
                    session.close()
                if job.lease:
                    # end is None: something that is not an Exception is passing through; the gateway is left off the radio
                    resume = end is not None and (end == "DONE" and job.kind in WRITES or not job.session_begun)
                    try:
                        job.result["gateway"] = job.lease.release(resume=resume)
                    except Exception as e:  # the job's own result is not rewritten by what happens to the gateway
                        job.result["gateway"] = "unknown"
                        job.result["gateway_detail"] = f"{type(e).__name__}: {e}"[:200]
                if end is not None:
                    job.state, job.user_action, job.step = end, None, None
                    self._emit(job, "update.state" if end in ("DONE", "ABORTED") else "update.failed")
            finally:
                engine_lock.release()
        return job.state

    def _fail(self, job, e):
        job.state, job.user_action = self._classify(job, e), None
        self._emit(job, "update.failed")
        return job.state

    def _classify(self, job, e):
        if not job.touched or (e.outcome == NOT_STARTED and job.state == "WRITING"):
            job.touched, e.outcome, state = False, NOT_STARTED, "ABORTED"
        elif e.outcome == FAILED:
            state = "FAILED"
        else:
            e.outcome, state = UNKNOWN, "UNKNOWN"
        job.error = e.as_dict()
        return state

    def _prepare(self, job, record):
        """Everything that can be refused without the radio."""
        if job.kind in ("identify", "config_backup"):
            return None, None
        if job.kind == "update":
            stuck = self.journal.unresolved(job.device_id)
            if stuck:
                raise UpdateError("unresolved_job", f"job {stuck['job_id']} ended {stuck['state']} after writing: recover first")
        if job.kind == "restore_stock":
            if not record.get("stock_app_sha256"):
                raise UpdateError("no_recovery_image", "this radio has no stock image from its own backup")
            data = _read(self.registry.stock_path(record))
            if layout.sha256(data) != record["stock_app_sha256"]:
                raise UpdateError("integrity_mismatch", "the stored stock image changed")
            return None, data
        if job.sha is None:                             # recover: back to the last one known to work
            return None, self._recovery_image(record, library.recovery_image(record))
        if job.sha == "before":                         # recover: back to what was there before the last write
            job.sha = None
            return None, self._recovery_image(record, (record.get("previous_app") or {}).get("sha256"))
        man, app = self.store.load(job.sha)
        self._state(job, "FETCHED")
        comp = man["compatible"]
        if record["data_flash_jedec"] not in comp["data_flash_jedec"] or record["program_flash_jedec"] not in comp["program_flash_jedec"]:
            raise UpdateError("incompatible", "this artifact does not list this radio's flash chips")
        if record.get("data_format") and man["compatible"]["data_format"] != record["data_format"]:
            raise UpdateError("data_format_change", f"the radio's data is {record['data_format']}, the artifact's "
                              f"{comp['data_format']}: there is no data-flash restore")
        self._state(job, "VALIDATED")
        if not self.store.authorized(job.sha, job.device_id):
            raise UpdateError("not_authorized", "the owner has not approved this SHA-256 for this radio")
        self._state(job, "AUTHORIZED")
        return man, app

    def _identify(self, job, session, record):
        chips = session.chip_ids()
        found = device.identify(self.registry, chips, lambda a: session.read("q128", a, a + layout.SECTOR))
        if found["device_id"] != record["device_id"]:
            raise UpdateError("wrong_radio", f"the radio on the cable is radio {found['label']}, the job is for radio {record['label']}")
        crcs = session.progmem_crcs()
        if crcs[:layout.BOOT_SECTORS] != record["bootloader_crcs"]:
            raise UpdateError("revision_mismatch", "the bootloader is not the one in this radio's backup")
        job.result["current"] = self.current_version(crcs)
        record["last_seen"] = dict(job.result["current"] or {}, at=time.time())
        self.registry.save(record)
        self._state(job, "IDENTIFIED")
        return crcs

    def current_version(self, crcs):
        """Which stored artifact the application region is, byte for byte, by the radio's own sector CRCs."""
        have = crcs[layout.APP_SECTORS.start:layout.APP_SECTORS.stop]
        for man in self.store.list():
            sha = man["application"]["sha256"]
            if layout.sector_crcs(layout.pad_app(self.store.load(sha)[1])) == have:
                return {"sha256": sha, "commit": man["commit"], "name": man["name"], "data_format": man["compatible"]["data_format"]}
        return None

    def _codec(self, session, record, crcs):
        """The codec must be there and be this radio's own before an application that needs it is written."""
        have = crcs[layout.SLOT_SECTORS.start:layout.SLOT_SECTORS.stop]
        if record.get("codec") and have == record["codec"]["crcs"]:
            return
        slot = session.read("progmem", layout.CODEC_SLOT, layout.PROGMEM)
        if not self.tool.codec_slot_valid(slot):
            raise UpdateError("codec_missing", "there is no whole codec slot in the radio: use the FP3 kit's first install or a recovery image")
        if record.get("codec"):
            raise UpdateError("codec_changed", "the codec slot is whole but is not the one recorded for this radio")
        record["codec"] = device.codec_record(slot)
        self.registry.save(record)

    def _recovery_image(self, record, sha):
        if not sha:
            raise UpdateError("no_recovery_image", "no saved application for this radio")
        return library.read(self.data_dir, record, sha)

    def _back_up_current(self, job, session, record, crcs):
        """Before the first byte is written, what is in the application region now exists on this computer."""
        current = job.result["current"]
        if current:
            data = layout.pad_app(self.store.load(current["sha256"])[1])      # equal to the radio's, sector for sector
        else:
            data = session.read("progmem", layout.APP_BASE, layout.CODEC_SLOT, self._progress(job, "backup_read"))
            if data[:4] == layout.VENDOR_WORD:
                raise UpdateError("initial_install_required", "the radio holds the maker's firmware: the first install is the FP3 kit's")
        sha = library.keep(self.data_dir, record, data)
        last = library.of(record)["installed"]
        # an image that was never seen to start does not become "what to go back to"
        if not (record.get("previous_app") and last and last["image"] == sha and last["reboot"] != "confirmed"):
            record["previous_app"] = {"sha256": sha, "at": time.time(), "artifact": current and current["sha256"]}
        self.registry.save(record)
        self._state(job, "BACKED_UP")

    def _write_and_verify(self, job, session, image, expected_app, keep_from):
        """Write ``image`` from 0xC000 and read the whole program flash back. ``expected_app`` covers 0xC000 up to
        ``keep_from``; the bootloader and everything from ``keep_from`` must keep their CRCs."""
        with job.lock:
            if job.cancel_flag.is_set():
                raise Cancelled()
            job.writing = True
        before = session.progmem_crcs()
        self._state(job, "WRITING")
        written, kept = session.write_app(image, self._progress(job, "write"))
        job.result.update(sectors_written=written, sectors_unchanged=kept)
        self._state(job, "VERIFYING", "read_back")
        back = session.read("progmem", 0, layout.PROGMEM, self._progress(job, "read_back"))
        a, b = layout.APP_BASE, keep_from
        wrong = []
        if layout.sector_crcs(back[:a]) != before[:layout.BOOT_SECTORS]:
            wrong.append("bootloader")
        if back[a:b] != expected_app:
            wrong.append("application")
        if b < layout.PROGMEM and layout.sector_crcs(back[b:]) != before[b // layout.SECTOR:]:
            wrong.append("codec slot")
        if wrong:
            raise UpdateError("readback_mismatch", "program flash differs: " + ", ".join(wrong), FAILED)
        job.verified = True

    def _update(self, job, session, record, crcs, man, app):
        session.check_image_board(app)
        current = job.result["current"]
        if current and current["data_format"] != man["compatible"]["data_format"]:
            raise UpdateError("data_format_change", "the installed version keeps another data format: there is no data-flash restore")
        self._codec(session, record, crcs)
        self._back_up_current(job, session, record, crcs)
        self._write_and_verify(job, session, layout.pad_app(app), layout.pad_app(app), layout.CODEC_SLOT)
        self._file_installed(job, record, man, layout.pad_app(app))

    def _recover(self, job, session, record, crcs, man, image):
        """The radio's application is in doubt, so it is neither identified nor backed up. The bootloader, the calibration
        and the codec were checked: an update never writes them."""
        image = image if len(image) == layout.APP_REGION else layout.pad_app(image)
        session.check_image_board(image)
        self._codec(session, record, crcs)
        self._write_and_verify(job, session, image, image, layout.CODEC_SLOT)
        self._file_installed(job, record, man, image)

    def _restore_stock(self, job, session, record, crcs, man, data):
        end = layout.APP_BASE + (len(data) + layout.SECTOR - 1) // layout.SECTOR * layout.SECTOR
        self._write_and_verify(job, session, data, data + b"\xff" * (end - layout.APP_BASE - len(data)), end)

    def _file_installed(self, job, record, man, image):
        """Read back equal: it is what the radio holds now, whatever happens to this process next."""
        if man is None:         # an image from the radio's own history: name it from the store when it is one
            sha = layout.sha256(image)
            for m in self.store.list():
                if layout.sha256(layout.pad_app(self.store.load(m["application"]["sha256"])[1])) == sha:
                    man, job.sha = m, m["application"]["sha256"]
                    break
        library.installed(record, library.keep(self.data_dir, record, image), man=man, artifact=man and man["application"]["sha256"],
                          job_id=job.id)
        record["last_seen"] = {"sha256": man and man["application"]["sha256"], "commit": man and man["commit"],
                               "name": man and man["name"], "at": time.time()}
        if man:
            record["data_format"] = man["compatible"]["data_format"]
        self.registry.save(record)

    def _inspect(self, *a):
        """kind identify: the identification above was the whole job"""

    def _config_backup(self, job, session, record, crcs, man, app):
        folder = os.path.join(self.data_dir, "backups", record["device_id"])
        need = layout.DATAFLASH + (1 << 20)
        os.makedirs(folder, exist_ok=True)
        if shutil.disk_usage(folder).free < need:
            raise UpdateError("disk_full", "not enough room for a data-flash backup")
        data = session.read("q128", 0, layout.DATAFLASH, self._progress(job, "data_backup"))
        path = os.path.join(folder, time.strftime("%Y%m%d-%H%M%S") + "-q128.bin")
        layout.write_atomic(path, data)
        record["data_backup"] = {"sha256": layout.sha256(data), "path": path, "at": time.time(), "restorable": False}
        self.registry.save(record)
        job.result["data_backup"] = record["data_backup"]["sha256"]

    def _finish_write(self, job, record, man):
        """The bytes are verified. Whether the radio runs them is a separate question, asked here."""
        if man is None and job.sha:
            man = self.store.load(job.sha)[0]
        seen = job.result["confirmation"] = {"bytes": "verified", "reboot": "unconfirmed", "identity": "not_checked"}
        if job.kind == "restore_stock":
            record["last_seen"] = {"at": time.time(), "stock": True}
            record.pop("library", None)         # the maker's firmware: none of our versions is current any more
            self.registry.save(record)
        try:
            self._state(job, "WAIT_RESTART", user_action="restart_radio")
            end = time.monotonic() + self.restart_wait_s
            while not job.restarted.wait(0.05):
                if time.monotonic() > end:
                    raise UpdateError("restart_unconfirmed", "nobody said whether the radio started", UNKNOWN)
            if not job.restart_answer:
                seen["reboot"] = "failed"
                raise UpdateError("radio_did_not_start", "the operator reported that the radio did not start", FAILED)
            seen["reboot"] = "confirmed"
            if man is None or not self.post_check:
                seen["identity"] = "not_checked"
            elif man.get("get_info") is False:  # the package says its firmware cannot answer
                seen["identity"] = "unavailable"
            else:
                self._state(job, "CHECKING", "get_info")
                try:
                    info = self.post_check(job.lease.port)
                    job.result["radio_reports"] = info
                    postcheck.compare(info, record, man)
                except UpdateError as e:
                    seen["identity"] = "mismatch" if e.outcome == FAILED else "no_answer"
                    raise
                seen["identity"] = "confirmed"
        finally:
            if job.kind != "restore_stock":
                library.observed(record, reboot=seen["reboot"], identity=seen["identity"])
                self.registry.save(record)
                if job.sha and man is not None:
                    self.store.record_install(job.sha, job.device_id, job.id, **seen)

def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise UpdateError("no_recovery_image", str(e))
