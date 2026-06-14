from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from repositories.settings_repository import SettingsRepository
from services.execution_service import ExecutionService

LogCallback = Callable[[str], None]


class SchedulerEngine:
    def __init__(self, log_callback: LogCallback | None = None) -> None:
        self.settings_repo = SettingsRepository()
        self.execution_service = ExecutionService(self.settings_repo)
        self.log_callback = log_callback or (lambda msg: None)
        self.stop_event = threading.Event()
        self.state_file = Path("database/scheduler_state.txt")
        self.state_file.parent.mkdir(parents=True, exist_ok=True)

    def log(self, msg: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {msg}"
        self.log_callback(line + "\n")
        Path("logs").mkdir(exist_ok=True)
        with open("logs/worker.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def _last_daily_key(self) -> str:
        try:
            return self.state_file.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def _set_daily_key(self, key: str) -> None:
        self.state_file.write_text(key, encoding="utf-8")

    def should_run_now(self) -> bool:
        settings = self.settings_repo.load()
        now = datetime.now()
        try:
            hour, minute = [int(x) for x in settings.horario_execucao.split(":", 1)]
        except Exception:
            hour, minute = 2, 0
        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        daily_key = now.strftime("%Y-%m-%d")
        return now >= scheduled and self._last_daily_key() != daily_key

    def run_pending_once(self) -> bool:
        if not self.should_run_now():
            return False
        self.log("Horário configurado atingido. Iniciando execução incremental por NSU.")
        ok = self.execution_service.run_once(origem="agendado", log_callback=self.log)
        self._set_daily_key(datetime.now().strftime("%Y-%m-%d"))
        self.log("Execução agendada finalizada com status: " + ("sucesso" if ok else "erro"))
        return ok

    def loop(self) -> None:
        settings = self.settings_repo.load()
        self.log(f"Worker iniciado. Horário diário configurado: {settings.horario_execucao}.")
        if settings.executar_ao_iniciar_servico:
            self.log("Configuração executar_ao_iniciar_servico=true. Rodando agora.")
            self.execution_service.run_once(origem="startup", log_callback=self.log)
        while not self.stop_event.is_set():
            settings = self.settings_repo.load()
            try:
                self.run_pending_once()
            except Exception as exc:
                self.log(f"Erro no scheduler: {exc}")
            wait_seconds = max(15, int(settings.intervalo_verificacao_segundos or 60))
            self.stop_event.wait(wait_seconds)

    def stop(self) -> None:
        self.stop_event.set()
