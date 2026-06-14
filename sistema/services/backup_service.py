"""Backup automático do banco de dados SQLite (V8.6).

Usa a SQLite Backup API nativa (sqlite3.Connection.backup) para garantir
consistência mesmo com WAL ativo e leituras/escritas simultâneas.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from loguru import logger


class BackupService:
    """Cria e gerencia backups diários do banco de dados SQLite."""

    DB_FILENAME = "nfe_downloader.db"
    GLOB_PATTERN = "nfe_downloader_*.db"

    def __init__(
        self,
        db_path: Path,
        backup_dir: Path,
        keep_days: int = 30,
    ) -> None:
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir)
        self.keep_days = max(1, int(keep_days))

    def fazer_backup(self) -> Path:
        """Cria backup com timestamp usando a SQLite Backup API.

        Garante consistência com WAL sem precisar bloquear a aplicação.
        Remove backups antigos além de keep_days.
        Retorna o caminho do novo backup.
        """
        if not self.db_path.exists():
            raise FileNotFoundError(f"Banco de dados não encontrado: {self.db_path}")

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        backup_path = self.backup_dir / f"nfe_downloader_{timestamp}.db"

        try:
            src = sqlite3.connect(str(self.db_path), timeout=30)
            dst = sqlite3.connect(str(backup_path))
            with src, dst:
                src.backup(dst, pages=200, sleep=0.05)
            src.close()
            dst.close()
        except Exception as exc:
            try:
                backup_path.unlink(missing_ok=True)
            except Exception:
                pass
            raise RuntimeError(f"Falha ao criar backup: {exc}") from exc

        size_kb = backup_path.stat().st_size / 1024
        logger.info("Backup criado: {} ({:.1f} KB)", backup_path.name, size_kb)
        self._limpar_antigos()
        return backup_path

    def _limpar_antigos(self) -> None:
        """Remove backups mais antigos que keep_days."""
        if not self.backup_dir.exists():
            return
        cutoff = datetime.now() - timedelta(days=self.keep_days)
        removidos = 0
        for f in self.backup_dir.glob(self.GLOB_PATTERN):
            try:
                if datetime.fromtimestamp(f.stat().st_mtime) < cutoff:
                    f.unlink()
                    removidos += 1
            except Exception:
                pass
        if removidos:
            logger.info("Backup: {} arquivo(s) antigo(s) removido(s) (retenção {} dias).", removidos, self.keep_days)

    def listar_backups(self) -> list[dict[str, Any]]:
        """Retorna lista de backups disponíveis (mais recente primeiro)."""
        result: list[dict[str, Any]] = []
        if not self.backup_dir.exists():
            return result
        for f in sorted(self.backup_dir.glob(self.GLOB_PATTERN), reverse=True):
            try:
                stat = f.stat()
                result.append({
                    "path": str(f),
                    "nome": f.name,
                    "tamanho_kb": round(stat.st_size / 1024, 1),
                    "data": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })
            except Exception:
                pass
        return result

    def ultimo_backup(self) -> dict[str, Any] | None:
        """Retorna informações do backup mais recente, ou None se não houver."""
        backups = self.listar_backups()
        return backups[0] if backups else None

    def info_resumida(self) -> str:
        """Texto curto para exibição na GUI."""
        ub = self.ultimo_backup()
        if not ub:
            return "Nenhum backup encontrado."
        return f"{ub['data']}  —  {ub['nome']}  ({ub['tamanho_kb']} KB)"
