"""Capture or verify conformance vectors against the default branch. Run by hand, never from a test.

    .venv/bin/python -m tests._conformance_capture --stem <stem> --basis <commit>
    .venv/bin/python -m tests._conformance_capture --all --verify-against origin/main
    .venv/bin/python -m tests._conformance_capture --stem <stem> --check-guards

Capture reads the stem from ``git archive <basis> workspace-template/scripts`` -- never
from the working tree -- and the inputs and intent from ``<stem>.cases.py``. It writes
nothing when:

* it runs inside pytest (a test must never be able to regenerate an expectation);
* the basis is not an ancestor of ``origin/main`` (a branch commit can vanish), the stem
  does not define its listed names there, or it imports the project's own package;
* a case's declared intent differs from the basis, a refusal never entered the stem, the
  stem lets a ``RecursionError`` or ``MemoryError`` out, or a case gives different
  outcomes on two runs, in another order, or under another ``PYTHONHASHSEED``; those
  replays run in new processes, which also report what the stem and its siblings
  import from outside the standard library, and refuse a vector whose call opens,
  lists or stats a path outside the scripts directory, asks for the working
  directory, or looks up or lists environment variables (``Tripwire`` says what
  that misses);
* the function list is incomplete, a statement line inside the stem's functions is
  executed by no vector and not declared, or a guard is off the refusal's path or
  leaves its vector green when removed. Guards are removed in a child process with a
  time limit and a throwaway working directory, home and temp directory, and never
  for a vector whose path leads on to code declared effectful; a child that ends
  before it has said it is done is a problem, whatever its exit status;
* a vector line at the tip of ``origin/main`` would change or disappear without a
  ledger entry, or ``origin/main`` has changed the file since this branch was cut
  (merge it first). The working copy of the vector file is never the baseline.

``--verify-against`` and ``--check-guards`` write nothing, need no network and exit 0 or
1. Verifying repeats every capture check against the recorded basis and compares each
stored vector with what that basis does; ``--all`` covers every stem and every vector
file on the ref. Checking guards runs the guard and setup checks alone.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
import platform
import queue
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

from tests import _conformance as conformance
from tests import _conformance_basis as basis
from tests import _conformance_cases as cases_api

#: Hash seeds every vector is replayed under, each in a process of its own.
HASH_SEEDS = tuple(str(seed) for seed in range(8))
#: Seconds the replay processes get together before the stragglers are stopped.
REPLAY_TIMEOUT = 120
#: Seconds one vector's guard removal, or loading the instrumented stem, may take before the process is stopped.
REMOVAL_TIMEOUT = 20
#: Bytes above which a written vector file gets a warning: reviews and merges of larger files are slow.
SIZE_WARNING = 1_000_000


class CaptureRefused(RuntimeError):
    pass


def refused(problems: list[str]) -> CaptureRefused:
    """One refusal for a list of problems, each said once."""
    return CaptureRefused("\n  " + "\n  ".join(dict.fromkeys(problems)))


def require_default_ref(ref: str) -> None:
    if ref not in conformance.DEFAULT_REFS:
        raise CaptureRefused(f"{ref!r} is not a default-branch ref; vectors are bound to "
                             f"{' or '.join(conformance.DEFAULT_REFS)} and to nothing a checkout can move")


def commit_of(checkout: conformance.Checkout, ref: str) -> str:
    commit = checkout.commit(ref)
    if commit is None:
        raise CaptureRefused(f"{ref!r} does not name a commit here")
    return commit


def require_ancestor(checkout: conformance.Checkout, basis_commit: str, ref: str) -> None:
    require_default_ref(ref)
    if checkout.git("merge-base", "--is-ancestor", basis_commit, commit_of(checkout, ref)).returncode != 0:
        shallow = checkout.git("rev-parse", "--is-shallow-repository").stdout.strip() == b"true"
        raise CaptureRefused(f"basis {basis_commit[:12]} is not an ancestor of {ref} in this checkout; vectors are "
                             "captured from a commit on the default branch, which survives a squash merge"
                             + (" (this checkout is shallow: fetch the default branch with its history)"
                                if shallow else ""))


def baseline_of(checkout: conformance.Checkout, path: Path, ref: str) -> conformance.Baseline:
    """``path`` at the tip of ``ref`` (``None`` when it is not there yet) and where this branch was cut."""
    require_default_ref(ref)
    try:
        return checkout.baseline(path)
    except conformance.HistoryUnavailable as reason:
        raise CaptureRefused(f"cannot read the committed baseline: {reason}") from None


@contextlib.contextmanager
def basis_tree(checkout: conformance.Checkout, commit: str) -> Iterator[Path]:
    archive = checkout.git("archive", "--format=tar", commit, "--", conformance.SOURCE_TREE)
    if archive.returncode != 0:
        raise CaptureRefused(f"git archive of {commit[:12]} failed: {archive.stderr.decode(errors='replace')}")
    with tempfile.TemporaryDirectory(prefix="conformance-basis-") as scratch:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as bundle:
            bundle.extractall(scratch, filter="data")
        yield Path(scratch) / conformance.SOURCE_TREE


def fresh_module(scripts: Path, stem: str) -> ModuleType:
    """A new module object for every call."""
    return conformance.ScriptTree("basis", scripts).load(stem)


def basis_module(scripts: Path, stem: str, pyproject: Path) -> ModuleType:
    """The basis stem, loaded only once its imports are known not to bring in behaviour from elsewhere."""
    path = scripts / f"{stem}.py"
    if not path.is_file():
        raise CaptureRefused(f"{stem}.py does not exist at the basis")
    found = basis.import_problems(stem, path.read_text(encoding="utf-8"), scripts, pyproject)
    if found:
        raise refused(found)
    try:
        return fresh_module(scripts, stem)
    except (Exception, SystemExit) as error:
        raise CaptureRefused(f"{stem}.py does not load at the basis: {type(error).__name__}: {error}") from None


class Tripwire:
    """Notes what a vector's call reaches outside its arguments. Installed in a replay process only.

    Seen, when code of the scripts directory is on the stack and no module is being
    imported or executed: every audited file, process and network event (``open``,
    ``os.listdir``, ``os.scandir``, ``os.mkdir``, ``os.remove``,
    ``subprocess.Popen``, ``socket.connect`` and their kin), and calls of
    ``os.stat``, ``os.lstat``, ``os.access``, ``os.readlink``, ``os.statvfs``,
    ``os.getcwd`` and ``os.getcwdb``, and lookups in and iteration over
    ``os.environ``, which are replaced for the purpose. A path inside the scripts
    directory is let through: loading a sibling script is no outside read. So is a
    ``stat`` of a directory above it, which is how a loader finds the real path of
    the scripts directory itself. So is a path inside the installed ``tzdata``
    package, the one place a vector's time zones come from
    (``conformance.pinned_zones``); the system's zone directories are outside like
    any other path.

    A vector that declares ``needs`` a distribution may also read that distribution:
    every file of it as the installed metadata lists them (its package and its
    ``.dist-info`` directory; an entry that leaves the distribution, by ``..`` or an
    absolute path, is not part of it), and the directories on ``sys.path`` as the import
    system and ``importlib.metadata`` look through them to find it. Only reading is let
    through: opening a file for reading, looking at a path, listing a directory; a write,
    a removal, a rename or a new directory inside the distribution is refused like any
    other outside effect. The allowance is for that vector alone; every other path
    stays refused.

    An import is under way while the import system finds and loads a module or
    executes its code (``IMPORTING``). Its other functions are calls like any other:
    a loader asked for a file's bytes (``pkgutil.get_data``, ``get_data`` of a
    loader the stem built) reads that file and is seen.

    Not seen: the clock, randomness, the locale and other state without an audit
    event; what an extension module does without raising one; ``stat`` results
    taken from a directory entry; ``len(os.environ)``; the top-level code of a
    module or sibling the call imports or loads; and reads through a file object
    or descriptor handed in as an argument.
    """

    AUDITED = ("os.", "shutil.", "glob.", "pathlib.", "tempfile.", "subprocess.", "socket.", "urllib.", "http.",
               "sqlite3.", "ftplib.", "smtplib.", "webbrowser.")
    REPLACED = ("stat", "lstat", "access", "readlink", "statvfs", "getcwd", "getcwdb")
    #: What only looks at a path: allowed on the directories above the scripts directory as well.
    LOOKS = ("os.stat", "os.lstat", "os.access", "os.readlink")
    #: What lists a directory: allowed, for a vector that needs a distribution, on the directories of ``sys.path``.
    LISTS = ("os.listdir", "os.scandir", "os.walk", "os.fwalk", "glob.glob", "pathlib.Path.glob", "pathlib.Path.rglob")
    #: The frames of the import system below which a module is being found, loaded or executed:
    #: ``import`` and ``importlib.import_module`` pass through the first, a load from a spec
    #: through the next two, and a loader asked to run a module's code through the last.
    IMPORTING = {"<frozen importlib._bootstrap>": ("_find_and_load", "_load", "_load_unlocked"),
                 "<frozen importlib._bootstrap_external>": ("exec_module",)}

    def __init__(self, scripts: Path) -> None:
        self.roots = tuple(sorted({os.path.join(str(root), "") for root in (scripts, os.path.realpath(scripts))}))
        # Every vector reads its time zones from this installed dependency; the replay records its version.
        found = importlib.util.find_spec(conformance.ZONE_DATA) if conformance.zone_data_installed() else None
        zones = found.submodule_search_locations if found is not None else None
        self.allowed = self.roots + tuple(sorted({os.path.join(root, "") for place in zones or ()
                                                  for root in (place, os.path.realpath(place))}))
        self.vector: str | None = None
        self.needs: tuple[str, ...] = ()
        self.reached: dict[str, list[str]] = {}
        self.busy = False
        self._distributions: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}

    def distribution(self, name: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The directories (with a trailing separator) holding the files of an installed distribution, and the
        directories of ``sys.path``. Taken before the vector runs, and kept: what it reads is theirs."""
        if name not in self._distributions:
            roots, listed = set(), set()
            try:
                found = importlib.metadata.distribution(name)
                for item in found.files or ():
                    # A RECORD entry that leaves the distribution (``..``, an absolute path) is no part of it.
                    if not item.parts or ".." in item.parts or os.path.isabs(item.parts[0]) or item.parts[0] == "/":
                        continue
                    top = os.fspath(found.locate_file(item.parts[0]))
                    roots |= {os.path.join(place, "") for place in (top, os.path.realpath(top))}
            except importlib.metadata.PackageNotFoundError:
                pass
            for entry in sys.path:
                if entry:
                    listed |= {os.path.join(place, "") for place in (os.path.abspath(entry), os.path.realpath(entry))}
            self._distributions[name] = (tuple(sorted(roots)), tuple(sorted(listed)))
        return self._distributions[name]

    def install(self) -> None:
        sys.addaudithook(self.audit)
        for name in self.REPLACED:
            original, watched = getattr(os, name), self.watching(f"os.{name}", getattr(os, name))
            setattr(os, name, watched)
            # Code that asks what a function supports must get the answer it got for the original.
            for supported in (os.supports_dir_fd, os.supports_fd, os.supports_follow_symlinks,
                              os.supports_effective_ids):
                if original in supported:
                    supported.add(watched)
        os._Environ.__getitem__ = self.watching("os.environ", os._Environ.__getitem__, skip=1)
        os._Environ.__iter__ = self.watching("os.environ", os._Environ.__iter__, skip=1)

    def watching(self, what: str, function, skip: int = 0):
        def watched(*args, **kwargs):
            self.note(what, args[skip] if len(args) > skip else None)
            return function(*args, **kwargs)
        return watched

    def audit(self, event: str, args: tuple) -> None:
        if event == "open" or event.startswith(self.AUDITED):
            self.note(event, args[0] if args else None, args)

    @staticmethod
    def writes(detail: tuple) -> bool:
        """Does the audited ``open`` event say the file is opened for anything but reading?"""
        mode, flags = (*detail, None, None, None)[1:3]
        if isinstance(mode, str) and any(letter in mode for letter in "wxa+"):
            return True
        return isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))

    def reading(self, what: str, detail: tuple = ()) -> bool:
        """Is this event one that only reads: a look at a path, a listing, an open that is not for writing?"""
        return what in (*self.LOOKS, *self.LISTS) or (what == "open" and not self.writes(detail))

    def permits(self, name: str, what: str, path: str, detail: tuple = ()) -> bool:
        """May a vector that needs distribution ``name`` do ``what`` to ``path`` (which ends in a separator)?

        Inside the distribution's own directories it may read: open a file for reading, look at a path, list a
        directory. Writing, removing, renaming and creating are not reading and stay refused. On the directories
        of ``sys.path`` it may look and list, and open an entry that is not there (a zip file), never more.
        """
        roots, listed = self.distribution(name)
        real = os.path.join(os.path.realpath(path), "")
        reading = self.reading(what, detail)
        if reading and (path.startswith(roots) or real.startswith(roots)):
            return True
        if reading and (path in listed or real in listed):
            return True  # an entry of sys.path, which may be a zip file that is not there
        return what in self.LOOKS and any(root.startswith(path) for root in roots)

    def from_scripts(self) -> bool:
        """Is code of the scripts directory running, with no module being imported or executed?"""
        frame, found = sys._getframe(2), False
        while frame is not None:
            name = frame.f_code.co_filename
            if frame.f_code.co_name in self.IMPORTING.get(name, ()):
                return False
            found = found or name.startswith(self.roots)
            frame = frame.f_back
        return found

    def note(self, what: str, subject, detail: tuple = ()) -> None:
        if self.vector is None or self.busy:
            return
        self.busy = True  # what the checks below touch themselves is not the vector's doing
        try:
            if not self.from_scripts():
                return
            if isinstance(subject, (str, bytes, os.PathLike)) and what != "os.environ":
                path = os.path.join(os.path.abspath(os.fsdecode(subject)), "")
                if self.reading(what, detail) and (path.startswith(self.allowed)
                                                   or os.path.join(os.path.realpath(path), "").startswith(self.allowed)):
                    return
                if what in self.LOOKS and any(root.startswith(path) for root in self.roots):
                    return
                if any(self.permits(name, what, path, detail) for name in self.needs):
                    return
            elif isinstance(subject, int) and what in ("open", *(f"os.{name}" for name in self.REPLACED)):
                return  # a descriptor: whatever opened it was seen then, or it was handed in
            said = f"{what} {os.fsdecode(subject)!r}" if isinstance(subject, (str, bytes, os.PathLike)) else what
            found = self.reached.setdefault(self.vector, [])
            if said not in found:
                found.append(said)
        finally:
            self.busy = False


def replay_problems(scripts: Path, stem: str, vectors: list[dict], tripwire: Tripwire | None = None) -> list[str]:
    """Run every vector in a fresh load, in file order and reversed; a stateful stem disagrees."""
    problems = []
    for order in (vectors, list(reversed(vectors))):
        module = fresh_module(scripts, stem)
        for vector in order:
            if tripwire is not None:
                tripwire.vector, tripwire.needs = vector["id"], conformance.vector_needs(vector)
            try:
                found = conformance.observed_differences(module, vector)
            finally:
                if tripwire is not None:
                    tripwire.vector, tripwire.needs = None, ()
            if found:
                problems.append(f"{vector['id']}: a fresh load disagrees ({found[0]})")
    return problems


def replay_report(scripts: Path, stem: str, raw: bytes) -> tuple[list[str], set[str]]:
    """Replay the vector file ``raw`` in one new process per hash seed.

    Returns what disagrees there (an outcome that depends on hash order or on state),
    and the top-level modules from outside the standard library that those processes
    imported while loading the stem and running the vectors that need no distribution
    of their own (all of them, in a file where no vector declares ``needs``).
    """
    problems, modules, _ = replay_modules(scripts, stem, raw)
    return problems, modules


def replay_modules(scripts: Path, stem: str, raw: bytes) -> tuple[list[str], set[str], set[str]]:
    """``replay_report``, and also the modules once the vectors that declare ``needs`` have run too.

    The vectors without ``needs`` run first, on their own, in both orders: that is
    what runs where a distribution is not installed. Then every vector that can be run
    here runs, in file order and reversed, on a load of its own.
    """
    with tempfile.TemporaryDirectory(prefix="conformance-replay-") as scratch:
        path = Path(scratch) / f"{stem}.json"
        path.write_bytes(raw)
        # Each child writes its report to a file of its own: what the stem prints is never read as one.
        children = [(seed, subprocess.Popen(
            [sys.executable, "-m", "tests._conformance_capture", "--stem", stem, "--replay", str(scripts), str(path),
             "--report-file", str(Path(scratch) / f"report-{seed}.json")],
            cwd=conformance.REPO_ROOT, env={**os.environ, "PYTHONHASHSEED": seed}, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)) for seed in HASH_SEEDS]
        problems, modules, everything, deadline = [], set(), set(), time.monotonic() + REPLAY_TIMEOUT
        reached: dict[str, list[str]] = {}
        for seed, child in children:
            try:
                output = child.communicate(timeout=max(0.0, deadline - time.monotonic()))[0]
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                problems.append(f"under PYTHONHASHSEED={seed} the replay did not finish in {REPLAY_TIMEOUT} seconds; "
                                "a vector hangs or the stem waits for something")
                continue
            try:
                report = json.loads((Path(scratch) / f"report-{seed}.json").read_bytes())
            except (OSError, ValueError):
                # The report is the last thing a replay writes: without one it did not get through every vector.
                said = output.decode("utf-8", errors="replace").strip()[-600:]
                problems.append(f"under PYTHONHASHSEED={seed} the replay ended with status {child.returncode} and "
                                "without its report; the stem ends the process, or the replay failed"
                                + (f": {said}" if said else ""))
                continue
            modules.update(report["modules"])
            everything.update(report.get("modules_with_needs", report["modules"]))
            problems += [item for item in report.get("unused", []) if item not in problems]
            for name, found in report.get("reached", {}).items():
                reached.setdefault(name, found)
            if report["problems"]:
                problems.append(f"under PYTHONHASHSEED={seed} the basis gives other outcomes; the stem depends on "
                                f"hash order or keeps state: {' '.join(report['problems'])[:600]}")
    problems += [f"{name}: its call reaches outside its arguments ({'; '.join(found[:3])}"
                 + (f"; and {len(found) - 3} more" if len(found) > 3 else "") + "). What a vector records may "
                 "depend on its arguments and on the scripts beside the stem, and on nothing else: use an input "
                 "that is refused before that code, declare the code unreached as effectful, or exclude the function"
                 for name, found in reached.items()]
    return problems, modules, everything


def dependency_report(modules: set[str], pyproject: Path, stem: str) -> tuple[list[list[str]], list[str]]:
    """The distributions to record for what a replay imported, and those the project does not declare."""
    used, undeclared = basis.loaded_distributions(modules, pyproject)
    return used, [f"running {stem} imports {', '.join(undeclared)}, directly or through a sibling script, from a "
                  "distribution that pyproject.toml does not declare"] if undeclared else []


def optional_problems(needing: list[str], dependencies: list[list], used: list[list]) -> list[str]:
    """Do the vectors that declare ``needs`` bring in exactly the distributions they declare, and no other?

    ``dependencies`` is what the vectors without ``needs`` import, ``used`` what all of them import.
    """
    known = {entry[0] for entry in dependencies}
    brought = sorted(entry[0] for entry in used if entry[0] not in known)
    wrong = []
    if sorted(needing) != brought:
        wrong.append(f"vectors declare needs={needing}, and the distributions that only they import are {brought}; "
                     "declare exactly those on the vectors that import them")
    wrong += [f"needs={name!r} names a distribution the vectors without needs import as well: drop it from the "
              "vectors that declare it" for name in needing if name in known]
    return wrong


def dependency_difference(recorded: list[list], used: list[list]) -> str:
    """What to say about a file whose recorded dependencies are not what a replay finds here."""
    if [entry[:2] for entry in recorded] == [entry[:2] for entry in used]:
        pairs = list(zip(recorded, used, strict=True))
        unrecorded = [f"{now[0]} ({now[2]} here)" for entry, now in pairs if len(entry) < len(now)]
        if unrecorded and all(entry == now for entry, now in pairs if len(entry) == len(now)):
            return (f"the capture does not record the build of {', '.join(unrecorded)}; capture again, which "
                    "changes the capture line and no vector")
    return (f"captured with dependencies {recorded}, verifying with {used}; verify with the versions and builds "
            "the capture names")


def build_ledger(cases: cases_api.Cases, baseline: bytes | None, vectors: list[dict]) -> list[dict]:
    """Committed entries stay as they are; a new one must replace a committed line that really changed."""
    committed = conformance.ledger_of(baseline) if baseline else []
    lines = conformance.vector_lines(baseline) if baseline else {}
    current = {vector["id"]: conformance.canonical(vector) for vector in vectors}
    if len(cases.ledger) < len(committed):
        raise CaptureRefused("ledger entries on the default branch are missing from the cases file; they are permanent")
    ledger = []
    for index, (action, vector_id, reason) in enumerate(cases.ledger):
        if index < len(committed):
            entry = committed[index]
            if (entry["action"], entry["id"], entry["reason"]) != (action, vector_id, reason):
                raise CaptureRefused(f"ledger entry {index} differs from the one on the default branch; they are "
                                     "permanent")
            ledger.append(entry)
            continue
        if vector_id not in lines:
            raise CaptureRefused(f"{action}({vector_id}): there is no such vector on the default branch; a vector "
                                 "that is not there yet needs no ledger entry")
        if action == "restate" and current.get(vector_id) in (None, lines[vector_id]):
            raise CaptureRefused(f"restate({vector_id}): the vector is "
                                 f"{'absent' if vector_id not in current else 'unchanged'}; the entry records nothing")
        if action == "retire" and vector_id in current:
            raise CaptureRefused(f"retire({vector_id}): its case is still in the cases file")
        ledger.append({"action": action, "id": vector_id, "reason": reason,
                       "previous_sha256": conformance.line_sha256(lines[vector_id])})
    return ledger


def contained_guard_removal(scripts: Path, stem: str, raw: bytes) -> list[str]:
    """Run the guard removal for the vector file ``raw`` in a child process, and survive what it runs into.

    With a guard removed the stem runs on with the vector's arguments, whatever that
    code does. The child gets an empty directory as its working directory, home and
    temp directory, and one vector's removal gets ``REMOVAL_TIMEOUT`` seconds: a child
    that goes quiet is stopped, the vector it was on is reported, and a new child takes
    up the vectors after it. So is a child that ends before it has said that it is
    done, whatever its exit status: the stem ended the process, and the vectors after
    that one have not been checked yet. This limits accidents; it is not a sandbox.

    The child reports through a pipe of its own, one JSON object per line. What the
    stem writes to standard output or standard error, with or without a line end,
    never reaches that pipe and is kept only to be quoted when the child fails.
    """
    problems: list[str] = []
    after = None
    with tempfile.TemporaryDirectory(prefix="conformance-removal-") as scratch:
        path = Path(scratch) / f"{stem}.json"
        path.write_bytes(raw)
        while True:  # one child per vector that had to be stopped or that ended the process, plus the last
            room = Path(tempfile.mkdtemp(prefix="room-", dir=scratch))
            reports, channel = os.pipe()
            command = [sys.executable, "-m", "tests._conformance_capture", "--stem", stem, "--remove-guards",
                       str(scripts), str(path), "--report-fd", str(channel), *(["--after", after] if after else [])]
            # A session of its own, so that stopping it stops whatever the stem started as well.
            try:
                child = subprocess.Popen(command, cwd=room, env=removal_environment(room), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, pass_fds=(channel,),
                                         start_new_session=True)
            finally:
                os.close(channel)
            events: queue.Queue = queue.Queue()
            noise: list[str] = []

            def read_reports(source=reports, sink=events) -> None:
                with open(source, encoding="utf-8", errors="replace") as lines:
                    for line in lines:
                        sink.put(line)
                sink.put(None)  # every holder of the pipe's other end is gone

            def read_noise(source=child.stdout, kept=noise) -> None:
                for line in source:
                    kept[:] = [*kept[-2:], line.decode("utf-8", errors="replace").strip()]

            threading.Thread(target=read_reports, daemon=True).start()
            printed = threading.Thread(target=read_noise, daemon=True)
            printed.start()
            current, finished, done, garbled = None, False, False, False
            deadline = time.monotonic() + REMOVAL_TIMEOUT
            while True:
                try:
                    line = events.get(timeout=max(0.0, deadline - time.monotonic()))
                    if line is None:
                        child.wait(timeout=max(0.0, deadline - time.monotonic()))
                        finished = True
                except (queue.Empty, subprocess.TimeoutExpired):
                    line = None
                if line is None:
                    if not finished:
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                    break
                try:
                    event = json.loads(line)
                    current = event.get("vector", current)
                    problems += event.get("problems", [])
                    if "done" in event:
                        problems += event["done"]
                        done = True
                except (ValueError, AttributeError, TypeError):
                    garbled = True  # only the harness writes there: a line that is no report voids the run
                    continue
                deadline = time.monotonic() + REMOVAL_TIMEOUT  # what the stem prints does not buy it more time
            printed.join(timeout=1)
            if finished and done and not garbled and child.returncode == 0:
                return problems
            if garbled or done or current in (None, after):
                said = " ".join(noise[-3:])[-600:]
                return [*problems, f"the guard removal for {stem} "
                        + ("wrote something that is no report where its reports go" if garbled
                           else f"ended with status {child.returncode}" if finished else "did not start in time")
                        + (f": {said}" if said else "")]
            if finished:
                problems.append(f"{current}: the guard removal process ended with status {child.returncode} while "
                                "this vector ran, before it had reported the vector. With the guard gone the stem "
                                "runs on into code that ends the process. If that code reads or changes anything "
                                'outside its arguments, declare it unreached as effectful and give the vector '
                                'beyond="effectful: ..."; otherwise choose an input whose way past the guard '
                                "returns or raises")
            else:
                problems.append(f"{current}: guard removal did not finish within {REMOVAL_TIMEOUT} seconds and was "
                                "stopped. With the guard gone the stem runs on into code that loops, waits or works "
                                "for long. If that code reads or changes anything outside its arguments, declare it "
                                'unreached as effectful and give the vector beyond="effectful: ..."; otherwise '
                                "choose an input whose way past the guard ends quickly")
            after = current
    return problems


def removal_environment(room: Path) -> dict[str, str]:
    """What a guard-removal child runs under: ``room`` as its home and temp directory, and no bytecode written."""
    return {**os.environ, "HOME": str(room), "TMPDIR": str(room), "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": os.pathsep.join([str(conformance.REPO_ROOT), *filter(None, [os.environ.get("PYTHONPATH")])])}


def removal_child(stem: str, scripts: str, vector_file: str, after: str | None, report_fd: int) -> int:
    """The body of one ``contained_guard_removal`` process: one JSON line per event, written to ``report_fd``.

    The last event is ``done``. The parent takes nothing else for the end of the work,
    so a stem that ends the process on the way is not mistaken for a finished run.
    """
    path = Path(vector_file)
    document = conformance.parse_document(path.read_bytes(), name=path.name)
    reported: list[str] = []
    with open(report_fd, "w", encoding="utf-8") as channel:

        def report(event: dict) -> None:
            reported.extend(event.get("problems", []))
            channel.write(json.dumps(event) + "\n")
            channel.flush()

        found = basis.guard_removal_problems(document, Path(scripts), after=after, progress=report)
        # What was found before any vector ran (a guard that cannot be located) has not been reported yet.
        report({"done": [problem for problem in found if problem not in reported]})
    return 0


def basis_problems(document: dict, scripts: Path, module: ModuleType, cases: cases_api.Cases,
                   found: list[str] | None = None) -> list[str]:
    """Everything the basis tree has to confirm about a vector file, for capture and verify alike.

    Guard removal runs only on a file with no problem so far (``found`` included): on any
    other it would repeat that problem once per vector.
    """
    stem = document["stem"]
    source = (scripts / f"{stem}.py").read_text(encoding="utf-8")
    problems = (basis.own_source_problems(document, source)
                + conformance.surface_problems(document, source, module)
                + cases_api.cases_problems(document, cases, module)
                + basis.coverage_problems(document, source, lambda: fresh_module(scripts, stem), conformance.runnable))
    if problems or found:
        return problems
    return contained_guard_removal(scripts, stem, conformance.render_file(document))


def build(stem: str, basis_ref: str, ref: str, checkout: conformance.Checkout = conformance.HERE) -> bytes:
    """The vector file capture would write for ``stem``, or the reason there is none."""
    commit = commit_of(checkout, basis_ref)
    require_ancestor(checkout, commit, ref)
    tree = checkout.git("rev-parse", "--verify", f"{commit}^{{tree}}").stdout.decode("ascii").strip()
    path, pyproject = checkout.vector_dir / f"{stem}.json", checkout.root / "pyproject.toml"
    baseline = baseline_of(checkout, path, ref)
    if baseline.cut != baseline.tip:
        raise CaptureRefused(f"{baseline.where} has changed {path.name} since this branch was cut; merge the default "
                             "branch into this one, then capture")
    cases = cases_api.load_cases(stem, checkout.vector_dir / f"{stem}.cases.py")
    needing = sorted({name for case in cases.cases for name in case.needs})
    if absent := conformance.missing_needs(needing):
        raise CaptureRefused(f"cases of {stem} need {', '.join(absent)}, which is not installed in this interpreter; "
                             "a vector is captured by running it, so capture under an environment that has it")
    with basis_tree(checkout, commit) as scripts:
        module = basis_module(scripts, stem, pyproject)
        source_path = scripts / f"{stem}.py"
        source = source_path.read_text(encoding="utf-8")
        # Said together with whatever comes first, so that a name without vectors is never found last.
        unlisted = conformance.unlisted_names({case.target for case in cases.cases} | set(cases.excluded), source)
        vectors, problems = [], []
        for case in cases.cases:
            vector, found = cases_api.build_vector(case, module)
            vectors.append(vector)
            problems += found
        if problems:
            raise refused(unlisted + problems)
        # Traced on a load of its own: the module the vectors were just built on has its caches filled.
        coverage, problems = basis.coverage_record(vectors, cases.excluded, cases.unreached_lines, source,
                                                   lambda: fresh_module(scripts, stem))
        if unlisted or problems:
            raise refused(unlisted + problems)
        document = {
            "format": conformance.FORMAT, "format_version": conformance.FORMAT_VERSION,
            "stem": stem, "module": cases.module,
            "capture": {"commit": commit, "tree": tree, "python": platform.python_version(),
                        "implementation": sys.implementation.name, "pinned": conformance.PINNED,
                        "dependencies": [],
                        # Provisional where vectors need a distribution: the replay says which they really use.
                        **({"optional": [conformance.dependency_entry(name) for name in needing]} if needing else {}),
                        "source": f"{conformance.SOURCE_TREE}/{stem}.py",
                        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest()},
            "coverage": coverage,
            "surface": cases_api.surface_record(cases),
            "ledger": build_ledger(cases, baseline.tip, vectors),
            "vectors": vectors,
        }
        raw = conformance.render_file(document)
        problems = basis_problems(conformance.parse_document(raw, name=path.name), scripts, module, cases)
        if not problems:
            # The replay needs a complete file; what it imports is the one thing still to be written into it.
            problems, modules, everything = replay_modules(scripts, stem, raw)
            document["capture"]["dependencies"], undeclared = dependency_report(modules, pyproject, stem)
            problems += undeclared
            used, undeclared = dependency_report(everything, pyproject, stem)
            problems += [item for item in undeclared if item not in problems]
            problems += optional_problems(needing, document["capture"]["dependencies"], used)
            if needing and not problems:
                document["capture"]["optional"] = [entry for entry in used if entry[0] in needing]
            raw = conformance.render_file(document)
    problems += conformance.history_problems(baseline.tip, raw, baseline.where)
    if problems:
        raise refused(problems)
    return raw


def capture(stem: str, basis_ref: str, ref: str, checkout: conformance.Checkout = conformance.HERE) -> Path:
    """Write ``stem``'s vector file. The one place a vector file is written, and never inside pytest."""
    if "pytest" in sys.modules or "PYTEST_CURRENT_TEST" in os.environ:
        raise CaptureRefused("capture never writes inside pytest; tests compare against stored vectors only")
    path = checkout.vector_dir / f"{stem}.json"
    path.write_bytes(build(stem, basis_ref, ref, checkout))
    return path


def partly_checked(left_out: list[dict], document: dict, what: str, *, allowed: bool = False) -> str:
    """What to say about vectors that were left out because a distribution they need is not installed here."""
    absent = sorted({name for vector in left_out for name in conformance.missing_needs(vector)})
    optional = len(document["coverage"].get("optional", []))
    return (f"{len(left_out)} of {len(document['vectors'])} vectors need {', '.join(absent)}, which is not installed in "
            f"this interpreter, so they were not run and {what}; coverage.optional ({optional} lines) was not checked "
            "either. Run it in an environment that has the distribution"
            + ("" if allowed else ", or pass --allow-missing-optional to accept a partial result"))


def partly_guarded(left_out: list[dict], document: dict, *, allowed: bool = False) -> str:
    """What to say about refusal vectors whose guards were not removed because a distribution they need is absent."""
    absent = sorted({name for vector in left_out for name in conformance.missing_needs(vector)})
    guarded = sum(bool(vector["guards"]) for vector in document["vectors"])
    return (f"{len(left_out)} of the {guarded} refusal vectors with a guard need {', '.join(absent)}, which is not "
            "installed in this interpreter, so their guards were not removed and not checked here. Run it in an "
            "environment that has the distribution"
            + ("" if allowed else ", or pass --allow-missing-optional to accept a partial result"))


def verify(stem: str, ref: str, checkout: conformance.Checkout = conformance.HERE, *,
           allow_missing_optional: bool = False, notes: list[str] | None = None) -> list[str]:
    """Everything that keeps ``stem``'s vector file from being a capture of its recorded basis.

    Vectors that need a distribution which is not installed here cannot be run, and the
    file is then not verified: that is a problem, naming the distribution and the count,
    unless ``allow_missing_optional`` turns it into a line in ``notes``, in which case the
    result is partial and the caller must say so. Everything else is verified as usual.
    """
    path, pyproject = checkout.vector_dir / f"{stem}.json", checkout.root / "pyproject.toml"
    try:
        baseline = baseline_of(checkout, path, ref)
        if not path.is_file():
            if baseline.tip is not None and baseline.cut is None:
                return [f"{baseline.where} has gained {path.name} since this branch was cut; merge the default "
                        "branch into this one"]
            return [f"{path.name} is missing" + (f" although it is on {baseline.where}" if baseline.tip else "")]
        raw = path.read_bytes()
        document = conformance.parse_document(raw, name=path.name)
        recorded = document["capture"]
        commit = recorded["commit"]
        require_ancestor(checkout, commit, ref)
        problems, behind = conformance.history_report(baseline, raw)
        if behind:
            problems.append(conformance.behind_note(behind, baseline.where))
        tree = checkout.git("rev-parse", "--verify", f"{commit}^{{tree}}").stdout.decode("ascii").strip()
        if recorded["tree"] != tree:
            problems.append(f"capture.tree {recorded['tree'][:12]} is not the tree of {commit[:12]} ({tree[:12]})")
        if recorded["python"].split(".")[:2] != platform.python_version().split(".")[:2]:
            problems.append(f"captured under Python {recorded['python']}, verifying under "
                            f"{platform.python_version()}; verify under the same version line")
        cases = cases_api.load_cases(stem, checkout.vector_dir / f"{stem}.cases.py")
        with basis_tree(checkout, commit) as scripts:
            module = basis_module(scripts, stem, pyproject)
            source_path = scripts / f"{stem}.py"
            if recorded["source_sha256"] != hashlib.sha256(source_path.read_bytes()).hexdigest():
                problems.append(f"capture.source_sha256 is not the sha256 of {recorded['source']} at {commit[:12]}")
            left_out = [vector for vector in document["vectors"] if not conformance.runnable(vector)]
            for vector in document["vectors"]:
                if conformance.runnable(vector):
                    found = conformance.observed_differences(module, vector)
                    problems += [f"{vector['id']}: is not what {commit[:12]} does: {item}" for item in found[:1]]
            problems += basis_problems(document, scripts, module, cases, problems)
            if not problems:
                problems, modules, everything = replay_modules(scripts, stem, raw)
                used, undeclared = dependency_report(modules, pyproject, stem)
                problems += undeclared
                if recorded["dependencies"] != used:
                    problems.append(dependency_difference(recorded["dependencies"], used))
                if not left_out:
                    every, undeclared = dependency_report(everything, pyproject, stem)
                    brought = [entry for entry in every if entry[0] not in {item[0] for item in used}]
                    if recorded.get("optional", []) != brought:
                        problems.append(f"captured with optional dependencies {recorded.get('optional', [])}, "
                                        f"verifying with {brought}; verify with the versions and builds the capture "
                                        "names")
        if left_out:
            said = partly_checked(left_out, document, "are not verified", allowed=allow_missing_optional)
            if allow_missing_optional:
                notes.append(said) if notes is not None else None
            else:
                problems.append(said)
        return list(dict.fromkeys(problems))
    except (CaptureRefused, conformance.VectorFormatError) as refusal:
        return [str(refusal)]


def local_stems(checkout: conformance.Checkout = conformance.HERE) -> list[str]:
    """Every stem with a vector file or a cases file in the working tree."""
    return sorted({path.name.removesuffix(suffix) for suffix in (".json", ".cases.py")
                   for path in checkout.vector_dir.glob(f"*{suffix}")})


def all_stems(ref: str, checkout: conformance.Checkout = conformance.HERE) -> list[str]:
    """Every stem here, and every stem with a vector file at the tip of ``ref``: a deleted file is still checked."""
    require_default_ref(ref)
    there = {name.removesuffix(".json") for name in checkout.vector_names(commit_of(checkout, ref))}
    return sorted(there | set(local_stems(checkout)))


def check_guards(stem: str, checkout: conformance.Checkout = conformance.HERE, notes: list[str] | None = None, *,
                 allow_missing_optional: bool = False) -> list[str]:
    """Guard removal alone, against the basis the vector file records.

    A refusal vector whose distribution is not installed here is left out, and then the guards are not
    all checked: a problem, unless ``allow_missing_optional`` makes it a line in ``notes``.
    """
    path = checkout.vector_dir / f"{stem}.json"
    try:
        document = conformance.parse_document(path.read_bytes(), name=path.name)
        left_out = [vector for vector in document["vectors"] if vector["guards"] and not conformance.runnable(vector)]
        with basis_tree(checkout, document["capture"]["commit"]) as scripts:
            problems = contained_guard_removal(scripts, stem, path.read_bytes())
        if left_out:
            said = partly_guarded(left_out, document, allowed=allow_missing_optional)
            if allow_missing_optional:
                notes.append(said) if notes is not None else None
            else:
                problems = [*problems, said]
        return problems
    except (OSError, CaptureRefused, conformance.VectorFormatError) as refusal:
        return [str(refusal)]


def replay_child(stem: str, scripts: str, vector_file: str, report_file: str) -> int:
    """The body of one ``replay_report`` process: the last thing it does is write its report to ``report_file``."""
    path = Path(vector_file)
    document = conformance.parse_document(path.read_bytes(), name=path.name)
    before, root = set(sys.modules), Path(scripts).resolve()
    tripwire = Tripwire(Path(scripts))
    tripwire.install()
    plain = [vector for vector in document["vectors"] if not conformance.vector_needs(vector)]
    wanted = [vector for vector in document["vectors"] if conformance.runnable(vector)]
    problems = replay_problems(Path(scripts), stem, plain, tripwire)

    def elsewhere(name: str) -> bool:
        """Is this module something other than the stem and its sibling scripts?"""
        file = getattr(sys.modules.get(name), "__file__", None)
        return file is None or not Path(file).resolve().is_relative_to(root)

    def gained() -> list[str]:
        return sorted({name.split(".")[0] for name in set(sys.modules) - before if elsewhere(name)}
                      - sys.stdlib_module_names)

    plain_modules = gained()
    if len(wanted) != len(plain):
        problems += replay_problems(Path(scripts), stem, wanted, tripwire)
    unused = [f"{item['id']}: declares needs={name!r}, but its call imported nothing from that distribution; a vector "
              "that does not use it is a vector without needs" for item in wanted for name in conformance.unused_needs(item)]
    with_needs = sorted(set(gained()) | (conformance.IMPORTED_BY_NEEDS - sys.stdlib_module_names))
    Path(report_file).write_text(json.dumps({"problems": problems[:5], "modules": plain_modules,
                                             "modules_with_needs": with_needs, "reached": tripwire.reached,
                                             "unused": unused}),
                                 encoding="utf-8")
    return 1 if problems else 0


def size_warning(raw: bytes) -> str | None:
    """What to say about a vector file that has grown large, with the vectors that weigh most."""
    if len(raw) <= SIZE_WARNING:
        return None
    lines = sorted(conformance.vector_lines(raw).items(), key=lambda item: -len(item[1]))
    return (f"the file is {len(raw):,} bytes, over the {SIZE_WARNING:,} a vector file should stay under. The largest "
            "vectors: " + ", ".join(f"{name} ({len(line):,})" for name, line in lines[:5]) + ". An input repeats "
            "in its vector and in every result that carries it: use the smallest input that reaches the line, "
            "and one vector for each behaviour, not for each value")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--stem")
    which.add_argument("--all", action="store_true", help="every stem (with --verify-against or --check-guards)")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--basis", help="commit on the default branch the expectations are captured from")
    action.add_argument("--verify-against", metavar="REF", choices=conformance.DEFAULT_REFS,
                        help="check vector files against REF and their recorded basis; write nothing")
    action.add_argument("--check-guards", action="store_true",
                        help="remove each refusal vector's guards in a copy of the basis; write nothing")
    action.add_argument("--replay", nargs=2, help=argparse.SUPPRESS)
    action.add_argument("--remove-guards", nargs=2, help=argparse.SUPPRESS)
    parser.add_argument("--allow-missing-optional", action="store_true",
                        help="with --verify-against or --check-guards: accept that vectors needing a distribution this "
                             "interpreter lacks are not run. Said on stderr, and reported as only partly verified")
    parser.add_argument("--after", help=argparse.SUPPRESS)
    parser.add_argument("--report-file", help=argparse.SUPPRESS)
    parser.add_argument("--report-fd", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--ref", default=conformance.DEFAULT_REFS[0], choices=conformance.DEFAULT_REFS,
                        help="the default-branch ref a capture is bound to")
    options = parser.parse_args(argv)
    if options.replay:
        return replay_child(options.stem, *options.replay, options.report_file)
    if options.remove_guards:
        return removal_child(options.stem, *options.remove_guards, options.after, options.report_fd)
    try:
        if options.basis:
            if options.all:
                parser.error("--basis captures one stem; name it with --stem")
            path = capture(options.stem, options.basis, options.ref)
            document = conformance.parse_document(path.read_bytes(), name=path.name)
            refusals = sum("refusal" in vector["expect"] for vector in document["vectors"])
            print(f"wrote {path.relative_to(conformance.REPO_ROOT)}: {len(document['vectors'])} vectors "
                  f"({len(document['vectors']) - refusals} value, {refusals} refusal) from "
                  f"{document['capture']['commit']}; {document['coverage']['executed']} of "
                  f"{document['coverage']['statements']} statement lines executed")
            warning = size_warning(path.read_bytes())
            if warning:
                print(f"warning: {path.name}: {warning}", file=sys.stderr)
            return 0
        ref = options.verify_against or options.ref
        stems = [options.stem] if options.stem else all_stems(ref) if options.verify_against else local_stems()
    except (CaptureRefused, conformance.VectorFormatError) as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    failed = 0
    for stem in stems:
        notes: list[str] = []
        problems = (verify(stem, ref, allow_missing_optional=options.allow_missing_optional, notes=notes)
                    if options.verify_against
                    else check_guards(stem, notes=notes, allow_missing_optional=options.allow_missing_optional))
        for note in notes:
            print(f"note: {stem}: {note}", file=sys.stderr)
        for problem in problems:
            print(f"problem: {stem}: {problem}", file=sys.stderr)
        if options.verify_against:
            done = f"partly verified against {ref}" if notes else f"verified against {ref}"
        else:
            done = ("every guard that could be removed is on its refusal's path and turns its vector red; some were not "
                    "checked" if notes else
                    "every guard is on its refusal's path and, where it may be removed, turns its vector red")
        print(f"{stem}: {done if not problems else f'{len(problems)} problems'}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
