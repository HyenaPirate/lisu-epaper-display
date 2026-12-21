"""Local service commands and offline recovery."""
import subprocess
import sys
import time
from .core import installed, state, rollback, read, write
s = state()
action = sys.argv[1:] or ["status"]
if action==["status"]:
    print("Selected",installed(s["active"]),s)
    print("Last service report",read("status.json"))
elif action in (["check"],["install"],["rollback"]):
    status = subprocess.check_output(["systemctl","show","epaper-display","-p","ActiveState","--value"],text=True).strip()
    if status=="active":
        write("command.json",{"time":time.time(),"action":action[0]})
        print("Requested",action[0],"- use python3 -m updater status for the result")
    elif status in ("inactive","failed") and action==["rollback"]:
        rollback(s,"Offline rollback")
        print("Selected", installed(s["active"]))
    else:
        raise SystemExit("Service must be running to check or install")
else:
    raise SystemExit("python3 -m updater [status|check|install|rollback]")
