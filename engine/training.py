"""The trainer contract (self-learning phase 3). Standard library only: the trainer itself runs in its own Python.

train() takes a student profile, a dataset file (JSONL rows with "messages") and an output folder, and runs a sidecar
script in the training environment (settings["trainer_python"]). The sidecar must leave adapter.gguf (the LoRA adapter
llama-server loads with --lora) and train.json (its metrics) in the output folder. A missing runtime, a crash, an
out-of-memory error, a timeout, a refusal because the GPU is busy, or a missing output is a failed result, never an
exception: the night ends and the live build stays. The output folder is staging only; making it a build is the caller's.
trainer/README.md has the contract and the environment.
"""
import json
import os
import subprocess
import time
from pathlib import Path

SIDECAR = Path(__file__).resolve().parent.parent / "trainer" / "unsloth_sidecar.py"
GPU_BUSY_EXIT = 3  # the sidecar's exit code when more video memory is in use than trainer_max_idle_gb
OUTPUTS = ("adapter.gguf", "train.json")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _result(t0: float, error: str | None = None, adapter: Path | None = None, metrics: dict | None = None) -> dict:
    return {"ok": error is None, "adapter": str(adapter) if adapter else None, "metrics": metrics or {},
            "error": error, "seconds": round(time.time() - t0, 1)}


def _last_line(log: Path) -> str:
    lines = log.read_text(encoding="utf-8", errors="replace").strip().splitlines() if log.exists() else []
    return lines[-1].strip()[:300] if lines else "(no output)"


def _windows_job_for_suspended_process(proc: subprocess.Popen):
    """Put a suspended trainer and every child it creates into a kill-on-close Windows Job."""
    import ctypes
    import ctypes.wintypes as w

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in ("read_ops", "write_ops", "other_ops",
                                                            "read_bytes", "write_bytes", "other_bytes")]

    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", w.DWORD),
                    ("SchedulingClass", w.DWORD)]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimitInformation),
                    ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class ThreadEntry32(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD),
                    ("cntUsage", w.DWORD),
                    ("th32ThreadID", w.DWORD),
                    ("th32OwnerProcessID", w.DWORD),
                    ("tpBasePri", w.LONG),
                    ("tpDeltaPri", w.LONG),
                    ("dwFlags", w.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = w.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    kernel32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel32.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    kernel32.Thread32First.argtypes = [w.HANDLE, ctypes.POINTER(ThreadEntry32)]
    kernel32.Thread32Next.argtypes = [w.HANDLE, ctypes.POINTER(ThreadEntry32)]
    kernel32.OpenThread.restype = w.HANDLE
    kernel32.OpenThread.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel32.ResumeThread.restype = w.DWORD
    kernel32.ResumeThread.argtypes = [w.HANDLE]

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    assigned = False
    try:
        limits = ExtendedLimitInformation()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
        process_handle = w.HANDLE(int(proc._handle))
        if not kernel32.AssignProcessToJobObject(job, process_handle):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
        assigned = True

        # Popen closes the primary thread handle after CreateProcess. The process was
        # created CREATE_SUSPENDED, so find that thread and resume it only after assignment.
        snapshot = kernel32.CreateToolhelp32Snapshot(0x00000004, 0)  # TH32CS_SNAPTHREAD
        invalid = ctypes.c_void_p(-1).value
        if not snapshot or snapshot == invalid:
            raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
        thread = None
        try:
            entry = ThreadEntry32()
            entry.dwSize = ctypes.sizeof(entry)
            found = kernel32.Thread32First(snapshot, ctypes.byref(entry))
            while found:
                if entry.th32OwnerProcessID == proc.pid:
                    thread = kernel32.OpenThread(0x0002, False, entry.th32ThreadID)  # THREAD_SUSPEND_RESUME
                    break
                found = kernel32.Thread32Next(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
        if not thread:
            raise OSError(ctypes.get_last_error(), "could not find the suspended trainer thread")
        try:
            if kernel32.ResumeThread(thread) == 0xFFFFFFFF:
                raise OSError(ctypes.get_last_error(), "ResumeThread failed")
        finally:
            kernel32.CloseHandle(thread)
        return kernel32, job
    except BaseException:
        if assigned:
            kernel32.TerminateJobObject(job, 1)
        else:
            proc.kill()
        proc.wait()
        kernel32.CloseHandle(job)
        raise


def _close_job(job) -> None:
    if job is not None:
        kernel32, handle = job
        kernel32.CloseHandle(handle)


def _kill_tree(proc: subprocess.Popen, job=None) -> None:
    if os.name == "nt":
        if job is not None:
            kernel32, handle = job
            if not kernel32.TerminateJobObject(handle, 1):
                raise OSError("TerminateJobObject failed while stopping the trainer")
            proc.wait()
            return
        # Fallback for callers that did not start the process inside a Job.
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True,
                       creationflags=NO_WINDOW)
        if proc.poll() is None:
            proc.terminate()
        proc.wait()
    else:
        proc.kill()  # ponytail: no process group on POSIX; the app runs on Windows
        proc.wait()

def train(profile: dict, dataset: Path, out: Path, log: Path, settings: dict, sidecar: Path = SIDECAR) -> dict:
    """Train one adapter. Returns {"ok", "adapter", "metrics", "error", "seconds"}; the sidecar's output is appended to log."""
    t0 = time.time()
    python, llama_cpp = settings.get("trainer_python") or "", settings.get("trainer_llama_cpp") or ""
    if not python or not Path(python).is_file() or not llama_cpp or not Path(llama_cpp).is_dir():
        return _result(t0, "training runtime not installed (set trainer_python and trainer_llama_cpp)")
    out, log = Path(out), Path(log)
    out.mkdir(parents=True, exist_ok=True)
    for name in OUTPUTS:  # a stale output from an earlier run must not pass for this run's
        (out / name).unlink(missing_ok=True)
    (out / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    args = [python, str(sidecar), "--profile", str(out / "profile.json"), "--dataset", str(Path(dataset).resolve()),
            "--out", str(out.resolve()), "--llama-cpp", llama_cpp, "--max-idle-gb", str(settings["trainer_max_idle_gb"]),
            "--idle-wait-seconds", str(settings.get("trainer_idle_wait_seconds", 60))]
    minutes = settings["trainer_timeout_minutes"]
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as sink:
        # cwd=out: Unsloth writes its compiled cache to the working folder
        flags = NO_WINDOW | (0x00000004 if os.name == "nt" else 0)  # CREATE_SUSPENDED on Windows
        proc = subprocess.Popen(args, stdout=sink, stderr=subprocess.STDOUT, cwd=out, env=env, creationflags=flags)
        job = None
        try:
            if os.name == "nt":
                try:
                    job = _windows_job_for_suspended_process(proc)
                except OSError as exc:
                    return _result(t0, f"could not contain trainer process tree: {exc}")
            try:
                code = proc.wait(timeout=minutes * 60)
            except subprocess.TimeoutExpired:
                _kill_tree(proc, job)
                return _result(t0, f"trainer timed out after {minutes:g} minutes and was stopped")
            except BaseException:  # Ctrl+C, the app closing: the trainer must not keep the GPU
                _kill_tree(proc, job)
                raise
        finally:
            _close_job(job)
    if code == GPU_BUSY_EXIT:
        return _result(t0, f"trainer refused, GPU busy: {_last_line(log)}")
    if code != 0:
        return _result(t0, f"trainer failed with exit code {code}: {_last_line(log)}")
    missing = [name for name in OUTPUTS if not (out / name).is_file()]
    if missing:
        return _result(t0, f"trainer finished but wrote no {', '.join(missing)}")
    return _result(t0, adapter=out / "adapter.gguf", metrics=json.loads((out / "train.json").read_text(encoding="utf-8")))


class FakeTrainer:
    """Stands in for train() in tests: same call shape, no GPU. fail is None, "crash", "timeout" or "busy"."""

    ERRORS = {"crash": "trainer failed with exit code 1: fake crash",
              "timeout": "trainer timed out after 60 minutes and was stopped",
              "busy": "trainer refused, GPU busy: 15.0GB of video memory is already in use (limit 2.0GB)"}

    def __init__(self, fail: str | None = None):
        self.fail = fail

    def __call__(self, profile: dict, dataset: Path, out: Path, log: Path, settings: dict) -> dict:
        t0 = time.time()
        if self.fail:
            return _result(t0, self.ERRORS[self.fail])
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "adapter.gguf").write_bytes(b"GGUF fake adapter")
        metrics = {"steps": 1, "final_loss": 1.0, "peak_memory_gb": 0.0, "seconds": 0.0, "versions": {"fake": "1"},
                   "recipe": profile["recipe"]}
        (out / "train.json").write_text(json.dumps(metrics), encoding="utf-8")
        return _result(t0, adapter=out / "adapter.gguf", metrics=metrics)
