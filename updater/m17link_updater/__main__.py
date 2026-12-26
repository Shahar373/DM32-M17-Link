# SPDX-License-Identifier: MIT
"""python -m m17link_updater <command>. Engineering output is English; the operator's screens are the Hebrew GUI and web.

  gui                                   the Windows window
  agent --spool DIR --gateway URL | --standalone   the Pi service
  status                                what is registered and stored
  register --label A --kit-folder DIR   import the FP3 kit's verified backup of a radio
  add PACKAGE                           add a local package (zip or folder)
  import-fp3 KIT                        add the approved FP3 image from the owner's kit
  authorize SHA256 --label B            the owner's approval; asks for the last 8 digits
  build REF --profile P --work DIR      build a commit twice and store it as experimental
  export SHA256 FILE.zip                one stored package, to copy to the Pi's inbox
"""
import argparse
import json
import signal
import sys
import time

from .errors import UpdateError
from . import releases
from .service import Controller, default_data_dir


def main(argv=None):
    ap = argparse.ArgumentParser(prog="m17link_updater", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", help="private data folder (outside the repository)")
    ap.add_argument("--tool", help="RadioFoundry checkout at the pinned commit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("gui").add_argument("--port")
    a_ = sub.add_parser("agent")
    a_.add_argument("--spool", required=True)
    a_.add_argument("--inbox")
    mode = a_.add_mutually_exclusive_group(required=True)        # never chosen by what happens to answer
    mode.add_argument("--gateway", help="http://127.0.0.1:8480: the gateway owns the cable and hands it over")
    mode.add_argument("--standalone", action="store_true", help="no vehicle gateway on this machine: the lock alone")
    a_.add_argument("--token-file", help="with --gateway: an administrator token")
    sub.add_parser("status")
    r = sub.add_parser("register")
    r.add_argument("--label", required=True, choices=("A", "B"))
    r.add_argument("--kit-folder", required=True)
    sub.add_parser("add").add_argument("package")
    x = sub.add_parser("export")
    x.add_argument("sha256")
    x.add_argument("zip")
    sub.add_parser("import-fp3", help="the approved FP3 image from a kit folder or zip").add_argument("path")
    z = sub.add_parser("authorize")
    z.add_argument("sha256")
    z.add_argument("--label", required=True, choices=("A", "B"))
    b = sub.add_parser("build")
    b.add_argument("ref")
    b.add_argument("--repo", default=".")
    b.add_argument("--profile", default="m17link-fp3-full")
    b.add_argument("--work", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "gui":
            from .qtui import run
            return run(a.data, a.tool, a.port)
        if a.cmd == "agent":
            return agent(a)
        ctl = Controller(a.data, a.tool)
        if a.cmd == "status":
            print(json.dumps(ctl.status(), indent=1, ensure_ascii=False))
        elif a.cmd == "register":
            codec = ctl.tool.codec_slot_valid if not ctl.tool.problems() else None
            rec = ctl.registry.import_kit(a.kit_folder, a.label, codec_valid=codec)
            print(f"radio {a.label} registered: device_id {rec['device_id']}" + ("" if rec["codec"] else " (no codec record yet)"))
        elif a.cmd == "add":
            print(ctl.add_package(a.package))
        elif a.cmd == "import-fp3":
            print(releases.import_release(ctl.store, a.path))
        elif a.cmd == "export":
            print(ctl.store.export(a.sha256, a.zip))
        elif a.cmd == "authorize":
            rec = ctl.registry.by_label(a.label)
            print(f"Approve {a.sha256} for radio {a.label} ({rec['callsign']}). Type its last 8 digits:")
            ctl.authorize(a.sha256, rec["device_id"], sys.stdin.readline())
            print("approved")
        elif a.cmd == "build":
            from .build import build
            print(build(a.repo, a.ref, a.profile, a.work, ctl.store))
    except UpdateError as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1
    return 0


def agent(a):
    from .lease import GatewayClient, GatewayLease, LocalLease
    from .sources import LocalInbox
    from .spool import Server
    data = a.data or default_data_dir()
    if a.gateway:
        try:
            with open(a.token_file or "", encoding="utf-8") as f:
                token = f.read().strip()
        except OSError as e:
            raise UpdateError("gateway_auth", f"the token file cannot be read: {e}")
        leases = GatewayLease(GatewayClient(a.gateway, token), data)
    else:
        leases = LocalLease()
    ctl = Controller(data, a.tool, only_label="B", leases=leases)
    server = Server(a.spool, ctl)
    next_scan = 0.0
    signal.signal(signal.SIGTERM, signal.default_int_handler)      # stop like Ctrl-C: wait for a running write
    try:
        while True:
            if a.inbox and time.monotonic() >= next_scan and not ctl.busy():
                LocalInbox(a.inbox).fetch(ctl.store)
                next_scan = time.monotonic() + 15
            server.step()
            time.sleep(0.5)
    except KeyboardInterrupt:
        ctl.wait()                          # a write is never cut by stopping the service politely
        return 0


if __name__ == "__main__":
    sys.exit(main())
