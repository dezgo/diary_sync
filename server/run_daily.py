"""Run sync.py every day at 17:00 Sydney time, for ever (the container's CMD).

The diary run lives on the ai box: the vault is the Syncthing mirror in
~/vault (sends edits back to the PC and phone) and the selfie/POTD photos are
already here, uploaded by the phone to drop.appfoundry.cc. A run that crashes
is logged and the loop carries on; anything missed is picked up by the next
run's 30-day lookback.

    docker compose -p diary-sync exec diary-sync python sync.py   # run now
"""
import subprocess
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Australia/Sydney")
RUN_AT = (17, 0)


def next_run(now: datetime) -> datetime:
    t = now.replace(hour=RUN_AT[0], minute=RUN_AT[1], second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


while True:
    now = datetime.now(TZ)
    nxt = next_run(now)
    print(f"{now:%Y-%m-%d %H:%M} next diary run {nxt:%Y-%m-%d %H:%M %Z}", flush=True)
    while datetime.now(TZ) < nxt:  # short sleeps, so a host clock jump can't skip a day
        time.sleep(min(300, max(1, (nxt - datetime.now(TZ)).total_seconds())))
    rc = subprocess.call([sys.executable, "sync.py"])
    print(f"{datetime.now(TZ):%Y-%m-%d %H:%M} sync.py exited {rc}", flush=True)
