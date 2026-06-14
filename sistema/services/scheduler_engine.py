from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from repositories.settings_repository import SettingsRepository
from services.backup_service import BackupService
from services.execution_service import ExecutionService

LogCallback = Callable[[str], None]

DB_PATH = Path("database/nfe_downloader.db")


class SchedulerEngine:
    def __init__(self, log_callback: LogCallback | None = None) -> None:
        self.settings_repo = SettingsRepository()
        self.execution_service = ExecutionService(self.settings_repo)
        self.log_callback = log_callback or (lambda msg: None)
        self.stop_event = threading.Event()

        Path("database").mkdir(parents=True, exist_ok=True)
        self.state_file = Path("database/scheduler_state.txt")
        self.backup_state_file = Path("database/backup_state.txt")

    def log(self, msg: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {msg}"
        self.log_callback(line + "\n")
        Path("logs").mkdir(exist_ok=True)
        with open("logs/worker.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")

    # ── execução diária ──────────────────────────────────────────────────────

    def _last_daily_key(self) -> str:
        try:
            return self.state_file.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def _set_daily_key(self, key: str) -> None:
        self.state_file.write_text(key, encoding="utf-8")

    def _today_key(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def should_run_now(self) -> bool:
        settings = self.settings_repo.load()
        now = datetime.now()
        try:
            hour, minute = [int(x) for x in settings.horario_execucao.split(":", 1)]
        except Exception:
            hour, minute = 2, 0
        scheduled = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return now >= scheduled and self._last_daily_key() != self._today_key()

    def run_pending_once(self) -> bool:
        if not self.should_run_now():
            return False
        self.log("Horário configurado atingido. Iniciando execução incremental por NSU.")
        ok = self.execution_service.run_once(origem="agendado", log_callback=self.log)
        self._set_daily_key(self._today_key())
        self.log("Execução agendada finalizada com status: " + ("sucesso" if ok else "erro"))
        return ok

    # ── backup automático ────────────────────────────────────────────────────

    def _last_backup_key(self) -> str:
        try:
            return self.backup_state_file.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def _set_backup_key(self, key: str) -> None:
        self.backup_state_file.write_text(key, encoding="utf-8")

    def _should_backup_today(self) -> bool:
        return self._last_backup_key() != self._today_key()

    def run_backup_if_needed(self) -> bool:
        """Executa backup automático uma vez por dia (após a execução principal).

        Retorna True se o backup foi realizado nesta chamada.
        """
        if not self._should_backup_today():
            return False
        settings = self.settings_repo.load()
        backup_dir = Path(settings.backup_dir or "backups")
        keep_days = max(1, int(settings.backup_keep_days or 30))
        svc = BackupService(DB_PATH, backup_dir, keep_days)
        try:
            path = svc.fazer_backup()
            self._set_backup_key(self._today_key())
            self.log(f"Backup automático realizado: {path.name} ({path.stat().st_size // 1024} KB)")
            return True
        except Exception as exc:
            self.log(f"AVISO: Falha no backup automático: {exc}")
            return False

    # ── loop principal ───────────────────────────────────────────────────────

    def loop(self) -> None:
        settings = self.settings_repo.load()
        self.log(
            f"NF-e Downloader iniciado. Execução diária às {settings.horario_execucao}. "
            f"Backup automático ativo (retenção {settings.backup_keep_days} dias)."
        )
        if settings.executar_ao_iniciar_servico:
            self.log("Configuração executar_ao_iniciar_servico=true. Rodando imediatamente.")
            self.execution_service.run_once(origem="startup", log_callback=self.log)
            self.run_backup_if_needed()

        while not self.stop_event.is_set():
            settings = self.settings_repo.load()
            try:
                ran = self.run_pending_once()
                if ran:
                    self.run_backup_if_needed()
                else:
                    # Backup também roda no primeiro ciclo do dia caso a execução
                    # principal já tenha sido marcada como concluída (ex.: reinício do serviço).
                    self.run_backup_if_needed()
            except Exception as exc:
                self.log(f"Erro no scheduler: {exc}")
            wait_seconds = max(15, int(settings.intervalo_verificacao_segundos or 60))
            self.stop_event.wait(wait_seconds)

    def stop(self) -> None:
        self.stop_event.set()
