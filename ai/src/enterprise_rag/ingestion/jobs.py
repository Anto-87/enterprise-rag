"""Run ingestion in the background and report its progress."""

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from enterprise_rag.ingestion.pipeline import Progress

log = logging.getLogger(__name__)

Status = Literal["queued", "running", "completed", "failed"]


@dataclass
class Job:
    id: str
    source_types: list[str]
    status: Status = "queued"
    total: int = 0
    processed: int = 0
    chunks: int = 0
    failed: int = 0
    error: str = ""
    redactions: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """The shape the Go API and the UI expect."""
        out = {
            "id": self.id,
            "status": self.status,
            "source_types": self.source_types,
            "total": self.total,
            "processed": self.processed,
            "chunks": self.chunks,
            "failed": self.failed,
        }
        if self.error:
            out["error"] = self.error
        return out


# Runs one ingestion; calls the callback as it goes.
Runner = Callable[[Sequence[str], Callable[[Progress], None]], Progress]


class JobManager:
    """Keeps jobs in memory and runs one at a time.

    Starting a job while another is running returns the running one: two
    ingestions writing the same index at once would corrupt it.
    """

    def __init__(self, runner: Runner) -> None:
        self._runner = runner
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._active: Job | None = None
        self._thread: threading.Thread | None = None

    def start(self, source_types: Sequence[str]) -> Job:
        with self._lock:
            if self._active is not None:
                return self._active
            job = Job(id=f"job-{len(self._jobs) + 1}", source_types=list(source_types))
            self._jobs[job.id] = job
            self._active = job
            self._thread = threading.Thread(target=self._run, args=(job,), daemon=True)
            self._thread.start()
            return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def wait(self, timeout: float | None = None) -> None:
        """Block until the current job ends. For tests and scripts."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _update(self, job: Job, progress: Progress) -> None:
        with self._lock:
            job.total = progress.total
            job.processed = progress.processed
            job.chunks = progress.chunks
            job.failed = progress.failed
            job.redactions = dict(progress.redactions)

    def _run(self, job: Job) -> None:
        with self._lock:
            job.status = "running"
        try:
            final = self._runner(job.source_types, lambda p: self._update(job, p))
            self._update(job, final)
            with self._lock:
                job.status = "completed"
        except Exception as exc:
            log.exception("ingestion job %s failed", job.id)
            with self._lock:
                job.status = "failed"
                # The type is enough for the UI; the full error is in the log.
                job.error = f"Ingestion stopped: {type(exc).__name__}"
        finally:
            with self._lock:
                self._active = None
