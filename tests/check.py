import json
import shlex
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

base = Path(__file__).resolve().parent
tmp = tempfile.TemporaryDirectory(dir=base)
d = Path(tmp.name)
if not __debug__:
    sys.exit("Tests require assertions enabled")
env = dict(
    HOME=str(d),
    PATH="/usr/bin:/bin:/usr/sbin:/sbin",
    TEST_ROOT=str(d),
    CODEX_THREAD_ID="thread-a",
)
config = d / ".config/mac-queue/config.json"
config.parent.mkdir(parents=True)


def launch(*args, **changes):
    return sp.Popen(
        [sys.executable, str(base / "mock.py"), *args],
        env=dict(env, **changes),
        stdout=sp.PIPE,
        stderr=sp.PIPE,
        text=True,
    )


def check(proc, exit=0):
    out, err = proc.communicate(timeout=12)
    assert proc.returncode == exit, (proc.returncode, out, err)
    return out


def status():
    return check(launch("status"))


def waitfor(s):
    for _ in range(45):
        if s in status():
            return
        time.sleep(0.04)
    raise RuntimeError((s, status()))


def run(name, mode="gpu", secs=".4", *extra):
    args = ["run", mode, "--name", name, "--gb", "9", "--minutes", "1", *extra]
    if mode == "quiet":
        args += ["--approved"]
    return launch(
        *args,
        "--",
        "/bin/sh",
        "-c",
        f"echo {name} >> {shlex.quote(str(d / 'starts'))}; exec /bin/sleep {secs}",
    )


def hold():
    check(
        launch(
            "hold",
            "quiet",
            "--id",
            "slot",
            "--plan",
            "check",
            "--name",
            "bench",
            "--gb",
            "10",
            "--minutes",
            "1",
        )
    )


hold()
check(launch("cancel", "slot", CODEX_THREAD_ID="thread-b"), 2)
check(
    launch(
        "run",
        "quiet",
        "--claim",
        "slot",
        "--approved",
        "--",
        "/usr/bin/true",
        CODEX_THREAD_ID="thread-b",
    ),
    2,
)
check(
    launch(
        "run",
        "gpu",
        "--name",
        "nested",
        "--gb",
        "1",
        "--minutes",
        "1",
        "--",
        "/usr/bin/true",
        MAC_QUEUE_JOB="outer",
    ),
    2,
)
check(
    launch("run", "quiet", "--claim", "slot", "--", "/usr/bin/touch", str(d / "oops")),
    2,
)
assert not (d / "oops").exists()
check(launch("run", "quiet", "--claim", "slot", "--app", "--", "/usr/bin/true"), 2)
print("approval and ownership gates OK")
(d / "busy").touch()
check(
    launch(
        "run",
        "quiet",
        "--claim",
        "slot",
        "--approved",
        "--timeout",
        "1",
        "--",
        "/usr/bin/true",
    ),
    124,
)
assert "held" in status()
p = run("first")
waitfor("test process")
b = run("second")
waitfor("behind")
(d / "low").touch()
(d / "busy").unlink()
waitfor("file cache")
(d / "low").unlink()
check(p)
check(b)
assert (d / "starts").read_text().split() == ["first", "second"]
assert "held" in status()
print("process + memory gate, hold skipped, GPU FIFO OK")
builds = [run("b" + str(i), "build", "2") for i in range(4)]
waitfor("3 builds active")
assert status().count("running") == 3, status()
q = run("timed", "quiet", "1")
waitfor("timed")
later = run("last", "build")
for w in builds:
    check(w)
waitfor("waiting for ")
check(q)
check(later)
assert (d / "starts").read_text().split()[-2:] == ["timed", "last"]
print("three build slots, exclusive quiet + FIFO OK")
p = run("orphan", "gpu", "1.8")
waitfor("orphan")
for _ in range(100):
    if "orphan" in (d / "starts").read_text():
        break
    time.sleep(0.05)
else:
    raise AssertionError("orphan test did not start")
p.kill()
p.wait()
assert "orphan" in status()
b = run("recovery")
waitfor("waiting for ")
check(b)
assert "orphan" not in status()
print("wrapper death with live child + stale lock recovery OK")
check(
    launch("run", "quiet", "--claim", "slot", "--approved", "--", "/usr/bin/false"), 1
)
assert "held" in status()
check(launch("run", "quiet", "--claim", "slot", "--approved", "--", "/usr/bin/true"))
assert "empty" in status()
(d / "busy").touch()
p = run("cancel")
waitfor("test process")
check(launch("cancel", status().split()[1], CODEX_THREAD_ID="thread-b"), 2)
check(launch("cancel", status().split()[1]))
check(p, 125)
check(run("timeout", "quiet", "1", "--timeout", "1"), 124)
assert "empty" in status()
print("approved claim, failure hold, completion, cancellation and timeout OK")

(d / "busy").unlink()
for bad in (
    "{",
    "[]",
    '{"unknown":0}',
    '{"max_builds":false}',
    '{"large_prefixes":[""]}',
    '{"stop_below_pct":101}',
):
    config.write_text(bad)
    check(launch("config"), 125)
config.write_text(
    json.dumps(dict(max_builds=1, reserve_gb=120, model_names=["DemoModel"]))
)
assert json.loads(check(launch("config")))["model_names"] == ["demomodel"]
check(run("too-big", "build", ".1", "--timeout", "1"), 124)
config.write_text('{"max_builds":1}')
p = run("single", "build", "1.2")
waitfor("running")
b = run("delay", "build", ".1")
waitfor("1 build")
check(p)
check(b)
print("config validation, reserve and custom build limit OK")
config.write_text('{"monitor_seconds":1}')


def monitor(failure):
    marker = d / failure
    command = (
        "touch "
        + shlex.quote(str(marker))
        + "; sleep 8; touch "
        + shlex.quote(str(d / "escaped"))
    )
    if failure == "probe-error":
        command = "trap '' TERM; " + command
    p = launch(
        "run",
        "gpu",
        "--stop-below-pct",
        "10",
        "--name",
        failure,
        "--gb",
        "1",
        "--minutes",
        "1",
        "--",
        "/bin/sh",
        "-c",
        command,
    )
    out, err = p.communicate(timeout=7)
    assert p.returncode == 125 and "Stopping workload" in err, (out, err)
    assert marker.is_file() and not (d / "escaped").exists()
    marker.unlink()
    assert "empty" in status()


monitor("pressure")
monitor("probe-error")
print("low pressure and failed memory probe stop isolated process groups OK")
tmp.cleanup()
