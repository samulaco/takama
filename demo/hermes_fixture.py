"""Start the disposable demo with a verified, in-memory stand-in for paid Hermes."""
from pathlib import Path
import tempfile

import demo_host
from core import costs
from agents import providers


def simulated(argv, **kwargs):
    if "--query-file" in argv:
        text = Path(argv[argv.index("--query-file") + 1]).read_text()
        if "Write a photography brief" in text:
            return providers.Completed(0, "Photograph the ferry at dusk. Keep the horizon low.", "")
        return providers.Completed(0, "Simulated Hermes answer", "")
    return providers.Completed(0, "Provider: demo", "")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        demo_host.PausedHermes = lambda: providers.HermesCLI(
            run=simulated, binary="/demo/hermes", toolless_verified=True,
            calls=costs.HermesCalls(Path(root) / "calls.json"))
        demo_host.main()
