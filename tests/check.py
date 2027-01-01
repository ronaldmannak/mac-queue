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


def hold(key="slot", name="bench"):
    check(
        launch(
            "hold",
            "quiet",
            "--id",
            key,
            "--plan",
            "check",
            "--name",
            name,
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
# Keep all waiters blocked until their order has been checked.
(d / "busy").touch()
check(launch("priority", "--label", "batch", "--low"))
check(launch("priority", "--owner", "thread-a", "--high"))
jobs = []
ids = {}
for name, flags in [
    ("slow", ["--label", "batch"]),
    ("ordinary", ["--priority", "medium"]),
    ("urgent", []),
    ("override", ["--label", "batch", "--priority", "high"]),
    ("late", ["--last"]),
]:
    jobs.append(run(name, "gpu", ".1", *flags, "--timeout", "30"))
    waitfor(f" {name} [thread-a]")
    ids[name] = next(
        row.split()[1] for row in status().splitlines() if f" {name} [thread-a]" in row
    )


def order():
    return [r.split()[6] for r in status().splitlines() if r.startswith("waiting")]


original = ["urgent", "override", "ordinary", "slow", "late"]
assert order() == original, status()
check(launch("priority", "--label", "batch", "--high"))
check(launch("priority", "--owner", "thread-a", "--clear"))
assert order() == original
assert "Preview only" in check(launch("move", ids["slow"], "--front", "--dry-run"))
check(launch("move", ids["slow"], "no-such-job", "--front"), 2)
check(launch("move", ids["slow"], "--after", ids["slow"]), 2)
check(launch("move", ids["slow"], ids["slow"], "--back"), 2)
assert order() == original
check(launch("move", ids["late"], ids["slow"], "--front"))
assert order() == ["late", "slow", "urgent", "override", "ordinary"]
check(launch("move", ids["late"], "--back"))
check(launch("move", ids["slow"], "--last"))
assert order() == ["urgent", "override", "ordinary", "late", "slow"]
check(launch("move", ids["urgent"], "--after", ids["slow"]))
check(launch("move", ids["late"], "--before", ids["override"]))
check(launch("move", ids["ordinary"], "--priority", "high"))
expected = ["late", "override", "ordinary", "slow", "urgent"]
assert order() == expected
assert [
    row.split()[-1]
    for row in status().splitlines()
    if row.startswith("waiting") and "label=" not in row
] == ["[high]", "[high]", "[low]"]
(d / "busy").unlink()
for job in jobs:
    check(job)
assert (d / "starts").read_text().split()[-5:] == expected
print("priority FIFO, overrides, move operations, preview and execution order OK")
# Holds keep their rank and still require approval, even when marked high.
check(
    launch(
        "hold",
        "gpu",
        "--id",
        "held-priority",
        "--label",
        "batch",
        "--name",
        "reserved",
        "--gb",
        "1",
        "--minutes",
        "1",
        "--plan",
        "test",
    )
)
check(launch("priority", "--label", "batch", "--clear"))
assert "[high] label=batch" in status()
check(launch("run", "gpu", "--claim", "held-priority", "--", "/usr/bin/true"), 2)
(d / "busy").touch()
claimed = launch(
    "run",
    "gpu",
    "--claim",
    "held-priority",
    "--approved",
    "--timeout",
    "10",
    "--",
    "/usr/bin/true",
)
waitfor("waiting held-priority")
assert "[high] label=batch" in status()
(d / "busy").unlink()
check(claimed)
assert "empty" in status()
print("held priority, approval and claim OK")
# Revisions reflect explicit edits, never polling, passive shifts, or previews.
(d / "busy").touch()
runner = run("tracked", "gpu", ".1", "--timeout", "20")
waitfor("test process")
tracked = status().split()[1]
assert "rev 1 " in status()
check(launch("update", tracked, "--gb", "15", CODEX_THREAD_ID="other"), 2)
check(launch("update", tracked, "--plan", "cannot add approval"), 2)
check(
    launch(
        "update",
        tracked,
        "--name",
        "changed",
        "--gb",
        "12",
        "--minutes",
        "4",
        "--note",
        "new input",
        "--priority",
        "low",
    )
)
assert "rev 2 updated" in status() and "12 GB ~4m changed" in status()
check(launch("update", tracked, "--priority", "low", "--note", "new input"))
follower = run("later-job", "gpu", ".1", "--timeout", "20")
waitfor("later-job")
assert "rev 3 " in check(launch("move", tracked, "--front", "--dry-run"))
assert "rev 2 " in status()
check(launch("move", tracked, "--front"))
check(launch("move", tracked, "--front"))
rows = [r for r in status().splitlines() if r.startswith("waiting")]
assert tracked in rows[0] and "rev 3 " in rows[0] and "rev 1 " in rows[1]
(d / "busy").unlink()
check(runner)
check(follower)
assert (d / "starts").read_text().split()[-2:] == ["tracked", "later-job"]
print("stable tickets, owner checks, priority changes, preview and no-op revisions OK")

# Script pins survive a hold, queue changes, failed admission, and reviewed retry.
script = d / "script with spaces.sh"
marker = d / "script-ran"
script.write_text('echo original > "$1"\n')
check(
    launch(
        "hold",
        "gpu",
        "--id",
        "pinned",
        "--name",
        "check-pin",
        "--plan",
        "test",
        "--gb",
        "1",
        "--minutes",
        "1",
        "--check-script",
        str(script),
    )
)
claim = ("run", "gpu", "--claim", "pinned", "--approved", "--timeout", "10")
command = ("--", "/bin/sh", str(script), str(marker))
(d / "busy").touch()
pending = launch(*claim, *command)
waitfor("test process")
script.write_text('echo changed > "$1"\n')
check(launch("update", "pinned", "--check-script", str(script)), 2)
(d / "busy").unlink()
check(pending, 125)
assert "held" in status() and "script changed" in status() and not marker.exists()
check(launch(*claim, "--check-script", str(script), *command), 2)
updated = check(
    launch("update", "pinned", "--plan", "reviewed", "--check-script", str(script))
)
assert "rev 2 " in updated and "sha256" in updated
check(launch(*claim, *command))
assert marker.read_text().strip() == "changed"
marker.unlink()
(d / "busy").touch()
pending = launch(
    "run",
    "gpu",
    "--name",
    "missing-script",
    "--gb",
    "1",
    "--minutes",
    "1",
    "--timeout",
    "10",
    "--check-script",
    str(script),
    "--",
    "/usr/bin/touch",
    str(marker),
)
waitfor("test process")
script.unlink()
(d / "busy").unlink()
check(pending, 125)
assert "empty" in status() and not marker.exists()
print("changed and missing scripts rejected, reviewed hold retry OK")
# Central approval does not confer ownership.
hold()
hold("second", "other")
central = dict(CODEX_THREAD_ID="coordinator")
claim = ("run", "quiet", "--claim", "slot", "--approved")
cmd = ("--", "/usr/bin/true")
check(launch("approve", "slot", "missing", **central), 2)
check(launch("approve", "slot", "--revision", "2", **central), 2)
check(launch("approval", "slot"), 1)
watcher = launch("approval", "slot", "--wait", "5", "--revision", "1")
check(launch("approve", "slot", "second", "--revision", "1", **central))
token = check(watcher).strip()
assert token and status().count("approved by coordinator") == 2
check(launch("approve", "slot"))
assert token == check(launch("approval", "slot")).strip()
check(launch(*claim, "--approval-id", token, *cmd, **central), 2)
check(launch(*claim[:-1], "--approval-id", token, *cmd), 2)
check(launch(*claim, "--priority", "high", *cmd), 2)
check(launch("revoke", "slot", **central))
check(launch("revoke", "second", "slot", **central), 2)
assert check(launch("approval", "second")).strip()
check(launch(*claim, *cmd), 2)
check(launch("approve", "slot", **central))
check(launch(*claim, "--approval-id", token, *cmd), 2)
check(launch("update", "slot", "--plan", "check"))
assert check(launch("approval", "slot")).strip()
check(launch("update", "slot", "--plan", "different run"))
check(launch("approval", "slot", "--revision", "1"), 2)
check(launch("approval", "slot"), 1)
check(launch(*claim, *cmd), 2)
check(launch("approve", "slot", "--revision", "2", **central))
token = check(launch("approval", "slot")).strip()
check(launch(*claim, "--approval-id", token, "--", "/usr/bin/false"), 1)
check(launch("approval", "slot", "--wait", "1"), 1)
check(launch(*claim, *cmd), 2)
check(launch("approve", "slot", **central))
token = check(launch("approval", "slot")).strip()
(d / "busy").touch()
pending = launch(*claim, "--approval-id", token, *cmd)
waitfor("test process")
check(launch("approve", "slot", **central), 2)
check(launch("revoke", "slot", **central), 2)
check(launch(*claim, "--approval-id", token, *cmd), 2)
(d / "busy").unlink()
check(pending)
check(launch("run", "quiet", "--claim", "second", "--approved", *cmd))
assert "empty" in status()
print("central batch approval, owner claims, revisions, revocation and single use OK")
tmp.cleanup()
