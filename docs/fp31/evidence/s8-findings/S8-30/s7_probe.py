# SPDX-License-Identifier: MIT
"""S7's own reproduction of S8-30 and S8-31. Prints, judges nothing. Usage: python s7_probe.py CHECKOUT
Needs root and util-linux: it runs itself in a private mount namespace with an empty /run and /tmp, on pseudo-terminals. No real port."""
import json, os, pty, subprocess, sys, time, tty, select
ROOT = os.path.abspath(sys.argv[1])
if os.environ.get("S7_NS") != "1":
    sys.exit(subprocess.call(["unshare", "-m", sys.executable, os.path.abspath(__file__), ROOT], env=dict(os.environ, S7_NS="1")))
site = os.environ.get("S7_SITE", "")
subprocess.check_call(["mount", "-t", "tmpfs", "-o", "mode=755", "tmpfs", "/mnt"])      # the checkout and pyserial stay visible below /mnt
for n, d in (("tree", ROOT), ("site", site)):
    if d: os.mkdir("/mnt/" + n); subprocess.check_call(["mount", "--bind", d, "/mnt/" + n])
ROOT, site = "/mnt/tree", "/mnt/site" if site else ""
for d in ("/run", "/tmp"):
    subprocess.check_call(["mount", "-t", "tmpfs", "-o", "mode=" + ("755" if d == "/run" else "1777"), "tmpfs", d])
os.makedirs("/run/m17link"); os.chown("/run/m17link", 0, 991); os.chmod("/run/m17link", 0o775)
PP = os.pathsep.join(os.path.join(ROOT, p) for p in ("host/sdk/python", "updater", "tools/diagnostics"))
ENV = {"PATH": os.environ["PATH"], "PYTHONPATH": PP + (os.pathsep + site if site else ""), "PYTHONDONTWRITEBYTECODE": "1"}
UPD = "from m17link_updater.lease import LocalLease as L; import sys; x=L().acquire(sys.argv[1],'t'); print('HELD',flush=True); sys.stdin.read()"
SDK = "from m17link.lease import hold_port; import sys\nwith hold_port(sys.argv[1],'gateway','t',wait_s=0): print('HELD',flush=True); sys.stdin.read()"
def start(code, port, uid):
    p = subprocess.Popen(["setpriv", f"--reuid={uid}", f"--regid={uid}", "--clear-groups", sys.executable, "-c", code, port], env=dict(ENV, M17LINK_RUN_DIR="/run/m17link") if uid == 991 else ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = []
    while True:
        l = p.stdout.readline()
        if not l or l.startswith("HELD"): return p, "HELD" if l else "refused: " + (out[-1].strip()[:150] if out else "?")
        out.append(l)
def line():
    m, s = pty.openpty(); tty.setraw(m); tty.setraw(s); os.set_blocking(m, False); os.chmod(os.ttyname(s), 0o666); return m, s, os.ttyname(s)
def drain(m):
    b = b""
    while select.select([m], [], [], .2)[0]:
        try: b += os.read(m, 4096)
        except OSError: break
    return b
for order in (("updater", "gateway-side"), ("gateway-side", "updater")):
    m, s, port = line(); r = []
    ps = []
    for who in order:
        p, a = start(UPD if who == "updater" else SDK, port, 12345 if who == "updater" else 991); ps.append(p); r.append(f"{who}: {a}")
    print("S8-30 ", " | ".join(r), flush=True)
    for p in ps: p.kill()
client = "/tmp/rfoundry_debug.py"            # what RadioFoundry's debug client does to a port, without the client
open(client, "w").write("import os,sys\np=sys.argv[sys.argv.index('--port')+1]\nf=os.open(p,os.O_RDWR|os.O_NOCTTY)\nos.write(f,b'REQUEST!')\nprint('version: x')\n")
for t in ("diagnostics/fw_identify.py identify --port P --client C", "diagnostics/hw_collect.py collect --port P --client C --label A --out /tmp/hw --reps 1 --interval 0",
          "diagnostics/m17_packet_report.py --port P --client C", "device-diagnostics/devdiag.py collect --port P --client C --yes --out /tmp/dd",
          "firmware-validation/fwval.py stack --port P --client C", "firmware-validation/fwval.py identify --port P --client C",
          "preflight/PREFLIGHT_ID P C"):
    for held in (True, False):
        m, s, pts = line(); port = "/dev/ttyACM97"; os.symlink(pts, port); h = start(SDK, port, 0)[0] if held else None
        a = [x.replace("P", port) if x == "P" else client if x == "C" else x for x in t.split()]
        if "PREFLIGHT_ID" in a[0]:
            open("/tmp/pf.py", "w").write("import sys, types\nsys.path.insert(0, sys.argv[1] + '/tools/preflight')\nimport m17link_preflight as p\n"
                "p.read_only_id(types.SimpleNamespace(add=lambda *x: print(x)), types.SimpleNamespace(rfoundry_debug=sys.argv[3], approve_read_only_id=True, port=sys.argv[2]))\n")
            a = ["../../../tmp/pf.py", ROOT, port, client]
        if "--out" in a: a[a.index("--out") + 1] += str(time.time())
        try: q = subprocess.run([sys.executable, "/tmp/pf.py" if "pf.py" in a[0] else os.path.join(ROOT, "tools", a[0]), *a[1:]], env=dict(ENV, HOME="/tmp"), input="READ ONLY\n", capture_output=True, text=True, timeout=60, cwd="/tmp"); rc, o = q.returncode, (q.stdout + q.stderr).strip()
        except subprocess.TimeoutExpired: rc, o = "timeout", ""
        n = len(drain(m)); print(f"S8-31  {t.split()[0].split('/')[1]:22} {a[1][:9]:9} port {'held' if held else 'free'}: {n} bytes written, exit {rc}" + ("" if n else "   last: " + o.splitlines()[-1][:170] if o else ""), flush=True)
        os.unlink(port)
        if h: h.kill()
