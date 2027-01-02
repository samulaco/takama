"""Start the disposable demo with exploring on a fast clock: one real second is ten of its minutes."""
import time

import demo_host
from tables import explorer

FASTER = 600
# Just after midnight UTC, so the daily count never starts again during a check.
START = (int(time.time()) // 86400 + 1) * 86400
TICK = time.monotonic()

if __name__ == "__main__":
    explorer.TICK_EVERY = 60
    explorer.Explorer.__init__.__kwdefaults__["clock"] = lambda: START + (time.monotonic() - TICK) * FASTER
    demo_host.main()
