from __future__ import annotations

import contextlib
import io
import traceback
from pathlib import Path
from typing import Callable

from main import NFeDownloader, montar_periodo
from repositories.activity_repository import ActivityRepository
from repositories.settings_repository import AppSettings, SettingsRepository

LogCallback = Callable[[str], None]


class Tee(io.TextIOBase):
    def __init__(self, callback: LogCallback | None = None):
        super().__init__()
        self.callback = callback
        self.buffer: list[str] = []

    def write(self, s: str) -> int:
        if s:
            self.buffer.append(s)
            if self.callback:
                for line in s.splitlines(True):
                    self.callback(line)
        return len(s)

    def flush(self) -> None:
        return None

    def text(self) -> str:
        return "".join(self.buffer)


class ExecutionService:
    """Camada de orquestração da execução.

    Mantém a lógica fiscal original no `main.NFeDownloader`, mas fornece uma API
    limpa para GUI, worker agendado e Windows Service.
    """

    def __init__(self, settings_repo: SettingsRepository | None = None, activity_repo: ActivityRepository | None = None) -> None:
        self.settings_repo = settings_repo or SettingsRepository()
        self.activity_repo = activity_repo or ActivityRepository()

    def run_once(self, origem: str = "manual", log_callback: LogCallback | None = None, settings: AppSettings | None = None) -> bool:
        settings = settings or self.settings_repo.load()
        run_id = self.activity_repo.start_run(origem=origem, operacao=settings.operacao_padrao, mensagem="Execução iniciada")
        tee = Tee(log_callback)
        relatorio = str(Path("reports") / "relatorio_execucao.xlsx")
        try:
            with contextlib.redirect_stdout(tee), contextlib.redirect_stderr(tee):
                periodo = montar_periodo(settings.data_inicial, settings.data_final, settings.todos_periodos)
                app = NFeDownloader(
                    homologacao=settings.homologacao,
                    periodo=periodo,
                    max_workers=settings.max_workers,
                    max_consultas_por_empresa=settings.max_consultas,
                    pausa_entre_consultas=settings.pausa_entre_consultas,
                    download_dir=Path(settings.download_dir or "downloads"),
                )
                app.processar_empresas(
                    operacao=settings.operacao_padrao,
                    fonte_saidas=Path(settings.fonte_saidas) if settings.fonte_saidas else None,
                )
            self.activity_repo.finish_run(run_id, "sucesso", "Execução finalizada com sucesso", relatorio=relatorio)
            return True
        except Exception as exc:
            msg = f"{exc}\n{traceback.format_exc()}"
            if log_callback:
                log_callback(msg)
            self.activity_repo.finish_run(run_id, "erro", msg[:4000], relatorio=relatorio)
            return False


    def run_company(self, cnpj: str, origem: str = "gui_empresa", carga_inicial: bool = False, log_callback: LogCallback | None = None, settings: AppSettings | None = None) -> bool:
        settings = settings or self.settings_repo.load()
        operacao = "empresa_carga_inicial" if carga_inicial else "empresa"
        run_id = self.activity_repo.start_run(origem=origem, operacao=operacao, mensagem=f"Execução empresa {cnpj}")
        tee = Tee(log_callback)
        relatorio = str(Path("reports") / "relatorio_execucao.xlsx")
        try:
            with contextlib.redirect_stdout(tee), contextlib.redirect_stderr(tee):
                periodo = montar_periodo(settings.data_inicial, settings.data_final, settings.todos_periodos)
                app = NFeDownloader(
                    homologacao=settings.homologacao,
                    periodo=periodo,
                    max_workers=1,
                    max_consultas_por_empresa=settings.max_consultas,
                    pausa_entre_consultas=settings.pausa_entre_consultas,
                    download_dir=Path(settings.download_dir or "downloads"),
                    forcar_carga_inicial=carga_inicial,
                )
                app.processar_empresas(
                    operacao="empresa",
                    cnpj_especifico=cnpj,
                    fonte_saidas=Path(settings.fonte_saidas) if settings.fonte_saidas else None,
                )
            self.activity_repo.finish_run(run_id, "sucesso", "Execução da empresa finalizada com sucesso", relatorio=relatorio)
            return True
        except Exception as exc:
            msg = f"{exc}\n{traceback.format_exc()}"
            if log_callback:
                log_callback(msg)
            self.activity_repo.finish_run(run_id, "erro", msg[:4000], relatorio=relatorio)
            return False
