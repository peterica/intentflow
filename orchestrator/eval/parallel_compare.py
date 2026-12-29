"""
load_test.py against Ollama with OLLAMA_NUM_PARALLEL 1, 2 and 4 (issue #50,
docs/PHASE14_PARALLEL_AND_INTENTS.md). macOS only: it reads swap and memory figures there.

    VDB_HOST=http://localhost VDB_PORT=8080 PYTHONPATH=.:orchestrator \
        .venv/bin/python -m orchestrator.eval.parallel_compare --ollama /path/to/ollama

Needs a Weaviate that already holds the intents. It starts its own Ollama and API on ports of
their own for every run, so a running Ollama keeps its settings; unload the models of that one
first (`ollama ps`). About 15 minutes. Do nothing else on the machine meanwhile.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

import httpx

from orchestrator.eval import load_test

OLLAMA_URL, API_URL = "http://127.0.0.1:11435", "http://127.0.0.1:8010"
MODEL = "qwen2.5:3b-instruct"
# Each round: order of the parallel settings, order of the concurrent requests (as in Phase 13).
# The settings alternate so that a slow spell of the machine does not hit only one of them.
ROUNDS = [((1, 2, 4), (1, 2, 4, 8)), ((4, 2, 1), (8, 4, 2, 1)), ((2, 4, 1), (2, 8, 1, 4))]


def output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def memory() -> dict[str, Any]:
    vm, swap = output("vm_stat"), output("sysctl", "-n", "vm.swapusage")
    models = httpx.get(f"{OLLAMA_URL}/api/ps").json()["models"]
    return {
        "swap_used_mb": float(re.search(r"used = ([\d.]+)M", swap)[1]),
        "swapins": int(re.search(r"Swapins:\s+(\d+)", vm)[1]),
        "swapouts": int(re.search(r"Swapouts:\s+(\d+)", vm)[1]),
        "free_percent": int(re.search(r"free percentage: (\d+)%", output("memory_pressure"))[1]),
        "ollama_ps": [{k: m[k] for k in ("name", "size", "size_vram", "context_length")}
                      for m in models],
    }


def wait_for(url: str, process: subprocess.Popen, limit_s: float = 90) -> None:
    until = time.monotonic() + limit_s
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f"{process.args[0]} ended with {process.returncode}")
        try:
            if httpx.get(url).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"no answer from {url}")


def run(ollama: str, parallel: int, order: tuple[int, ...], requests: int, out: Path) -> None:
    key = "parallel-compare-key"
    env = {**os.environ, "OLLAMA_HOST": OLLAMA_URL, "OLLAMA_NUM_PARALLEL": str(parallel),
           "EDGE_API_KEYS": key, "LLM_PROVIDER": "ollama", "LLM_BASE_URL": OLLAMA_URL,
           "LLM_MODEL": MODEL}
    os.environ["EDGE_API_KEYS"] = key
    processes: list[subprocess.Popen] = []
    with tempfile.TemporaryDirectory() as directory:
        log = Path(directory) / "ollama.log"
        with log.open("wb") as ollama_log, (Path(directory) / "api.log").open("wb") as api_log:
            try:
                for command, stream, url in (
                    ([ollama, "serve"], ollama_log, f"{OLLAMA_URL}/api/version"),
                    ([sys.executable, "-m", "uvicorn", "orchestrator.app:app", "--port",
                      API_URL.rsplit(":", 1)[1]], api_log, f"{API_URL}/health"),
                ):
                    processes.append(subprocess.Popen(command, env=env, stdout=stream,
                                                      stderr=subprocess.STDOUT))
                    wait_for(url, processes[-1])
                before = memory()
                weaviate = f"{os.getenv('VDB_HOST', 'http://localhost')}:{os.getenv('VDB_PORT', '8080')}"
                code = load_test.main([
                    "--url", API_URL, "--concurrency", *map(str, order), "--requests", str(requests),
                    "--weaviate-url", weaviate, "--ollama-log", str(log), "--out", str(out),
                    "--note", "embedding, Weaviate and LLM are all real; API on the host, Weaviate in Docker",
                ])
                after = memory()
            finally:
                for process in reversed(processes):
                    process.terminate()
                for process in processes:
                    process.wait(30)
    if code:
        raise SystemExit(code)
    report = json.loads(out.read_text("utf-8"))
    applied = report["environment"]["ollama"]
    if applied != {"num_parallel": parallel, "slots": parallel}:
        raise RuntimeError(f"asked for {parallel} but Ollama applied {applied}")
    report["memory"] = {"before_load": before, "after_scenarios": after}
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print("memory:", json.dumps(report["memory"]), flush=True)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ollama", default="ollama", help="the Ollama executable")
    parser.add_argument("--requests", type=int, default=48, help="per scenario")
    parser.add_argument("--out-dir", type=Path, default=Path("orchestrator/eval/reports"))
    args = parser.parse_args(argv)
    for number, (settings, order) in enumerate(ROUNDS, start=1):
        for parallel in settings:
            print(f"\n== round {number}, OLLAMA_NUM_PARALLEL={parallel}, order {order}", flush=True)
            run(args.ollama, parallel, order, args.requests,
                args.out_dir / f"phase14_load_parallel{parallel}_run{number}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
