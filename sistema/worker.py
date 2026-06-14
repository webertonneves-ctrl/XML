from __future__ import annotations

import argparse
from datetime import datetime

from services.execution_service import ExecutionService
from services.scheduler_engine import SchedulerEngine

APP = "NF-e Downloader V8.6 Worker"


def print_log(msg: str) -> None:
    print(msg, end="" if msg.endswith("\n") else "\n", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=APP)
    parser.add_argument("--once", action="store_true", help="Executa uma vez imediatamente e encerra.")
    parser.add_argument("--loop", action="store_true", help="Mantém processo em segundo plano verificando o horário configurado.")
    args = parser.parse_args()

    if args.once:
        print(f"{APP} | execução única | {datetime.now():%Y-%m-%d %H:%M:%S}")
        ok = ExecutionService().run_once(origem="manual_worker", log_callback=print_log)
        return 0 if ok else 1

    engine = SchedulerEngine(log_callback=print_log)
    engine.loop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
