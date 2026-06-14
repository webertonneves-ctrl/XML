from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


class ActivityRepository:
    def __init__(self, db_path: Path = Path("database/nfe_downloader.db")) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS execucoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    origem TEXT NOT NULL,
                    operacao TEXT NOT NULL,
                    status TEXT NOT NULL,
                    inicio TEXT NOT NULL,
                    fim TEXT,
                    mensagem TEXT,
                    relatorio TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_execucoes_inicio ON execucoes(inicio DESC);
                """
            )
            conn.commit()

    def start_run(self, origem: str, operacao: str, mensagem: str = "") -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO execucoes (origem, operacao, status, inicio, mensagem) VALUES (?, ?, ?, ?, ?)",
                (origem, operacao, "executando", datetime.now().isoformat(timespec="seconds"), mensagem),
            )
            conn.commit()
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, mensagem: str = "", relatorio: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE execucoes SET status=?, fim=?, mensagem=?, relatorio=? WHERE id=?",
                (status, datetime.now().isoformat(timespec="seconds"), mensagem, relatorio, run_id),
            )
            conn.commit()

    def last_run(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM execucoes ORDER BY id DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM execucoes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def stats_documents(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT classificacao, COUNT(*) qtd FROM documentos WHERE status='salvo' GROUP BY classificacao"
            ).fetchall()
        return {str(r["classificacao"]): int(r["qtd"]) for r in rows}
