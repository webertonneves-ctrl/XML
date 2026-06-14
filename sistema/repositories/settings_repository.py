from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


@dataclass
class AppSettings:
    horario_execucao: str = "02:00"  # HH:MM
    operacao_padrao: str = "ambos"  # entradas | saidas | ambos | atualizar_todos
    homologacao: bool = False
    todos_periodos: bool = True
    data_inicial: str = ""
    data_final: str = ""
    download_dir: str = "downloads"
    fonte_saidas: str = ""
    max_workers: int = 3
    max_consultas: int = 200
    pausa_entre_consultas: float = 1.0
    executar_ao_iniciar_servico: bool = False
    intervalo_verificacao_segundos: int = 60
    backup_dir: str = "backups"
    backup_keep_days: int = 30


class SettingsRepository:
    def __init__(self, path: Path = Path("config/app_settings.json")) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.save(AppSettings())

    def load(self) -> AppSettings:
        try:
            data: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return AppSettings()
        defaults = asdict(AppSettings())
        defaults.update({k: v for k, v in data.items() if k in defaults})
        # Saneamento defensivo
        try:
            defaults["max_workers"] = max(1, min(int(defaults["max_workers"]), 10))
        except Exception:
            defaults["max_workers"] = 3
        try:
            defaults["max_consultas"] = max(1, min(int(defaults["max_consultas"]), 500))
        except Exception:
            defaults["max_consultas"] = 200
        return AppSettings(**defaults)

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
