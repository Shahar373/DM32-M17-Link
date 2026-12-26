# SPDX-License-Identifier: MIT
"""S8-31: a diagnostic tool writes nothing into a port that another program holds. SIMULATION: real processes and locks, a pseudo-terminal,
and a stand-in for RadioFoundry's client that opens the port and writes, as the real one does."""
import ast
import os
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
KIT = """import ast, contextlib, os, re, subprocess, sys
f = {root!r} + '/tools/fp3-kit/kit/fp3_kit.py'
ns = {{'os': os, 'sys': sys, 're': re, 'contextlib': contextlib, '__file__': f}}
tree = ast.parse(open(f, encoding='utf-8').read())
exec(compile(ast.Module([n for n in tree.body if getattr(n, 'name', '') == 'port_guard'], []), f, 'exec'), ns)
with ns['port_guard']({port!r}):
    subprocess.run([sys.executable, {client!r}, '--port', {port!r}])
"""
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


def run(tool, port, tmp_path, env):
    client = tmp_path / "rfoundry_debug.py"
    client.write_text(CLIENT)
    t = TOOLS[tool]
    if isinstance(t, str):
        argv = ["-c", t.format(root=str(ROOT), client=str(client), port=port)]
    else:
        argv = [str(ROOT / "tools" / t[0]), *(str(tmp_path / "out") if x == "OUT" else x for x in t[1:]), "--port", port, "--client", str(client)]
    return subprocess.run([sys.executable, *argv], env=env, input="READ ONLY\n", capture_output=True, text=True, timeout=60, cwd=tmp_path)


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_nothing_is_written_into_a_held_port(tool, tmp_path):
    cable = Cable()
    (tmp_path / "names").mkdir()
    (tmp_path / "names/sitecustomize.py").write_text(NAMES)
    env = environment(tmp_path / "run", "host/sdk/python")
    env["PYTHONPATH"] = f"{tmp_path / 'names'}{os.pathsep}{env['PYTHONPATH']}"
    h = subprocess.Popen([sys.executable, "-c", HOLDER, cable.port], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert h.stdout.readline().strip() == "HELD"
        r = run(tool, cable.port, tmp_path, env)
        time.sleep(0.1)
        said = r.stdout + r.stderr
        assert cable.written == 0, said
        assert "updater" in said, "the holder is named: " + said
        assert tool == "preflight" or r.returncode != 0             # the preflight's result is its report line
    finally:
        h.kill()
        h.wait()
    (tmp_path / "again").mkdir()
    r = run(tool, cable.port, tmp_path / "again", env)              # the holder is gone: the same tool reaches the port
    wait(lambda: cable.written >= 8, r.stdout + r.stderr, 5)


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
