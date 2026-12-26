# SPDX-License-Identifier: MIT
"""S8-31: a diagnostic tool writes nothing into a port that another program holds. SIMULATION: real processes and locks, a pseudo-terminal,
and a stand-in for RadioFoundry's client that opens the port and writes, as the real one does."""
import ast
import os
import shutil
import signal
import subprocess
import sys
import time

import pytest
from rig import ROOT, Cable, environment, wait

HOLDER = "import sys\nfrom m17link.lease import hold_port\nwith hold_port(sys.argv[1], 'updater', 'test', wait_s=0):\n    print('HELD', flush=True)\n    sys.stdin.read()"
CLIENT = """import os, sys
f = os.open(sys.argv[sys.argv.index('--port') + 1], os.O_RDWR | os.O_NOCTTY)
os.write(f, b'REQUEST!')
print('m17_stack.built=1')
"""
# the preflight's and the kit's own stages, without the files around them
PREFLIGHT = """import sys, types
sys.path.insert(0, {root!r} + '/tools/preflight')
import m17link_preflight as p
p.read_only_id(types.SimpleNamespace(add=print), types.SimpleNamespace(rfoundry_debug={client!r}, approve_read_only_id=True, port={port!r}))
"""
KIT = """import ast, contextlib, datetime, os, re, subprocess, sys, types
f = {root!r} + '/tools/fp3-kit/kit/fp3_kit.py'
def die(text, code=2):
    print(text)
    sys.exit(code)
yes = lambda *a, **k: True
radio = types.SimpleNamespace(name='B', p=lambda *a: os.path.join(os.getcwd(), *a))
ns = dict(os=os, sys=sys, re=re, contextlib=contextlib, datetime=datetime, subprocess=subprocess, __file__=f, die=die, tool_files=yes,
          radios=lambda a: (radio, None), f2=types.SimpleNamespace(pinned=yes), stamp=str, sha=die,
          REL={{'install_tools': {{'stubtool_sha256': '', 'stubtool_commit': ''}}}}, read_command=lambda r, what, port, *a: ({client!r}, ['--port', port]))
tree = ast.parse(open(f, encoding='utf-8').read().replace('/dev/tty[', '/dev/(?:tty|pts/)['))
exec(compile(ast.Module([n for n in tree.body if getattr(n, 'name', '') in ('port_guard', 'start_tool', 'cmd_read')], []), f, 'exec'), ns)
ns['cmd_read'](types.SimpleNamespace(what='read1', port={port!r}, data_flash=False, run=True))
"""
# in the child, a computer without the SDK installed
NO_SDK = '''
import sys
from importlib.machinery import PathFinder
class OnlyTheKits:
    def find_spec(name, path=None, target=None):
        if name == "m17link":
            found = PathFinder.find_spec(name, [x for x in sys.path if "/kit/" in x])
            if found is None:
                raise ImportError("no m17link here")
            return found
sys.meta_path.insert(0, OnlyTheKits)
'''
# in the child processes only: the tools take /dev/tty... names, and a pseudo-terminal is called /dev/pts/N
NAMES = """import re
_c = re.compile
re.compile = lambda p, *a: _c(p.replace('/dev/tty[A-Za-z0-9', '/dev/(?:tty|pts/)[A-Za-z0-9') if isinstance(p, str) else p, *a)
"""
TOOLS = {
    "fw_identify": ("diagnostics/fw_identify.py", "identify", "--out", "OUT"),
    "hw_collect": ("diagnostics/hw_collect.py", "collect", "--label", "A", "--reps", "1", "--interval", "0", "--out", "OUT"),
    "m17_packet_report": ("diagnostics/m17_packet_report.py",),
    "devdiag": ("device-diagnostics/devdiag.py", "collect", "--yes", "--out", "OUT"),
    "fwval_stack": ("firmware-validation/fwval.py", "stack", "--out", "OUT"),
    "fwval_identify": ("firmware-validation/fwval.py", "identify", "--out", "OUT"),
    "preflight": PREFLIGHT,
    "fp3_kit": KIT,
}
# opens the port itself and stays as it was reviewed (SHA-256): it runs on a PC without a gateway only (X-23)
KNOWN_OPEN = {"tools/fp3-kit/st02/st02.py"}


def start(tool, port, tmp_path, env, tools=ROOT / "tools", text=CLIENT, **k):
    client = tmp_path / "rfoundry_debug.py"
    client.write_text(text)
    t = TOOLS[tool]
    if isinstance(t, str):
        argv = ["-c", t.format(root=str(ROOT), client=str(client), port=port)]
    else:
        argv = [str(tools / t[0]), *(str(tmp_path / "out") if x == "OUT" else x for x in t[1:]), "--port", port, "--client", str(client)]
    p = subprocess.Popen([sys.executable, *argv], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tmp_path, **k)
    p.answer = "READ B\n" if tool == "fp3_kit" else "READ ONLY\n"
    return p


def run(*a):
    p = start(*a)
    out, err = p.communicate(p.answer, timeout=60)
    return subprocess.CompletedProcess(p.args, p.returncode, out, err)


def kit_layout(to, sdk=True):
    """As tools/scripts/make_phase9_kit.sh lays them out: the SDK is in sdk/python."""
    shutil.copytree(ROOT / "tools/diagnostics", to / "tools/diagnostics", ignore=shutil.ignore_patterns("__pycache__"))
    if sdk:
        shutil.copytree(ROOT / "host/sdk/python/m17link", to / "sdk/python/m17link", ignore=shutil.ignore_patterns("__pycache__"))
    return to / "tools"


@pytest.mark.parametrize("tool, kit", [*((t, False) for t in sorted(TOOLS)), ("fw_identify", True), ("hw_collect", True)])
def test_nothing_is_written_into_a_held_port(tool, kit, tmp_path):
    """``kit``: from the Phase 9 kit's folders, with nothing of the repository on the path (S8-54)."""
    tools = kit_layout(tmp_path / "kit") if kit else ROOT / "tools"
    cable = Cable()
    (tmp_path / "names").mkdir()
    (tmp_path / "names/sitecustomize.py").write_text(NAMES)
    env = environment(tmp_path / "run", "host/sdk/python")
    env["PYTHONPATH"] = f"{tmp_path / 'names'}{os.pathsep}{env['PYTHONPATH']}"
    own = env
    if kit:
        (tmp_path / "bare").mkdir()
        (tmp_path / "bare/sitecustomize.py").write_text(NAMES + NO_SDK)
        own = dict(env, PYTHONPATH=str(tmp_path / "bare"))
    h = subprocess.Popen([sys.executable, "-c", HOLDER, cable.port], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert h.stdout.readline().strip() == "HELD"
        r = run(tool, cable.port, tmp_path, own, tools)
        time.sleep(0.1)
        said = r.stdout + r.stderr
        assert cable.written == 0, said
        assert "updater" in said, "the holder is named: " + said
        assert tool == "preflight" or r.returncode != 0             # the preflight's result is its report line
    finally:
        h.kill()
        h.wait()
    (tmp_path / "again").mkdir()
    r = run(tool, cable.port, tmp_path / "again", own, tools)         # the holder is gone: the same tool reaches the port
    wait(lambda: cable.written >= 8, r.stdout + r.stderr, 5)


def test_without_the_sdk_nothing_is_opened_and_offline_work_goes_on(tmp_path):
    tools, cable = kit_layout(tmp_path / "kit", sdk=False), Cable()
    (tmp_path / "names").mkdir()
    (tmp_path / "names/sitecustomize.py").write_text(NAMES + NO_SDK)
    env = dict(os.environ, PYTHONPATH=str(tmp_path / "names"))
    r = run("fw_identify", cable.port, tmp_path, env, tools)
    assert r.returncode == 2 and "was not opened" in r.stderr and cable.written == 0, r.stdout + r.stderr
    for argv in (["fw_identify.py", "plan"], ["hw_collect.py", "plan", "--reps", "1"], ["hw_collect.py", "compare", "--help"]):
        r = subprocess.run([sys.executable, str(tools / "diagnostics" / argv[0]), *argv[1:]], env=env, capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_the_client_of_a_killed_tool_keeps_the_port_locked(tool, tmp_path):
    """S8-55: the tool dies without a last word, its client goes on writing. Nobody else may take the port until the client is gone too."""
    from m17link.devlock import holder, key_for, lock_path
    cable = Cable()
    (tmp_path / "names").mkdir()
    (tmp_path / "names/sitecustomize.py").write_text(NAMES)
    env = environment(tmp_path / "run", "host/sdk/python")
    env["PYTHONPATH"] = f"{tmp_path / 'names'}{os.pathsep}{env['PYTHONPATH']}"
    lock = lock_path(str(tmp_path / "run"), key_for(cable.port))
    p = start(tool, cable.port, tmp_path, env, text=CLIENT.replace("print(", "import time\nwhile True:\n    os.write(f, b'.')\n    time.sleep(.02)\nprint("), start_new_session=True)
    try:
        p.stdin.write(p.answer)
        p.stdin.flush()
        wait(lambda: cable.written >= 8, "the client writes")
        p.kill()
        p.wait()
        n = cable.written
        wait(lambda: cable.written > n + 3, "the client goes on")
        assert holder(lock), "the client writes and the port is free for others"
        r = subprocess.run([sys.executable, "-c", HOLDER, cable.port], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        assert r.returncode != 0 and "HELD" not in r.stdout and "diagnostics" in r.stderr, r.stdout + r.stderr
    finally:
        os.killpg(p.pid, signal.SIGKILL)                             # the client, and what stands between the two
        p.wait()
    wait(lambda: not holder(lock), "the lock ends with the client", 5)


def test_every_tool_that_starts_the_client_holds_the_port():
    """A new front end cannot come without the lock."""
    bare = set()
    for p in sorted((ROOT / "tools").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        src = p.read_text(encoding="utf-8")
        starts = any(isinstance(n, ast.List) and any(isinstance(e, ast.Constant) and e.value == "--port" for e in n.elts)
                     and any(w in ast.unparse(n) for w in ("client", "tool")) for n in ast.walk(ast.parse(src)))
        if (starts or "DebugLink(" in src or "stubtool.py" in src and "Popen" in src) and "with hold(" not in src and "port_guard(" not in src:
            bare.add(rel)
    assert bare == KNOWN_OPEN
