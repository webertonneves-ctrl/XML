from __future__ import annotations

import hashlib
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from models.cliente import Cliente


class DBHandler:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            self.conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;

                CREATE TABLE IF NOT EXISTS clientes (
                    cnpj TEXT PRIMARY KEY,
                    razao_social TEXT NOT NULL,
                    caminho_certificado_pfx TEXT NOT NULL,
                    senha_certificado TEXT NOT NULL DEFAULT '',
                    senha_hash TEXT NOT NULL,
                    uf TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    data_inicio_historico TEXT NOT NULL DEFAULT '2026-01-01',
                    carga_inicial_status TEXT NOT NULL DEFAULT 'pendente',
                    carga_inicial_inicio TEXT,
                    carga_inicial_fim TEXT
                );

                CREATE TABLE IF NOT EXISTS controle_nsu (
                    cnpj TEXT NOT NULL,
                    tipo TEXT NOT NULL,
                    ult_nsu TEXT NOT NULL DEFAULT '0',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (cnpj, tipo)
                );

                CREATE TABLE IF NOT EXISTS controle_bloqueios_sefaz (
                    cnpj TEXT PRIMARY KEY,
                    cstat TEXT NOT NULL,
                    motivo TEXT,
                    ult_nsu TEXT,
                    max_nsu TEXT,
                    bloqueado_ate TEXT NOT NULL,
                    ativo INTEGER NOT NULL DEFAULT 1,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_bloqueios_sefaz_ativo_ate
                    ON controle_bloqueios_sefaz(ativo, bloqueado_ate);

                CREATE TABLE IF NOT EXISTS documentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cnpj_cliente TEXT NOT NULL,
                    chave TEXT NOT NULL,
                    nsu TEXT,
                    schema TEXT,
                    tipo_xml TEXT NOT NULL,
                    classificacao TEXT NOT NULL,
                    origem TEXT NOT NULL,
                    data_documento TEXT,
                    emit_cnpj TEXT,
                    dest_cnpj TEXT,
                    chave_emit_cnpj TEXT,
                    modelo TEXT,
                    serie TEXT,
                    numero TEXT,
                    valor_total TEXT,
                    evento_tipo TEXT,
                    evento_seq TEXT,
                    caminho_arquivo TEXT,
                    status TEXT NOT NULL,
                    justificativa TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_documentos_cnpj_chave ON documentos(cnpj_cliente, chave);
                CREATE INDEX IF NOT EXISTS idx_documentos_classificacao ON documentos(cnpj_cliente, classificacao, status);
                CREATE INDEX IF NOT EXISTS idx_documentos_data ON documentos(cnpj_cliente, data_documento);
                CREATE INDEX IF NOT EXISTS idx_documentos_origem ON documentos(cnpj_cliente, origem, status);

                CREATE TABLE IF NOT EXISTS manifestacoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cnpj TEXT NOT NULL,
                    chave TEXT NOT NULL,
                    tipo_evento TEXT NOT NULL,
                    protocolo TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(cnpj, chave, tipo_evento)
                );

                CREATE TABLE IF NOT EXISTS pendencias_manifestacao (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cnpj_empresa TEXT NOT NULL,
                    chave_nfe TEXT NOT NULL,
                    modelo TEXT,
                    data_emissao TEXT,
                    cnpj_emitente TEXT,
                    cnpj_destinatario TEXT,
                    valor_total TEXT,
                    origem TEXT NOT NULL DEFAULT 'distribuicao_dfe',
                    status TEXT NOT NULL DEFAULT 'pendente',
                    nsu TEXT,
                    motivo TEXT,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    UNIQUE(cnpj_empresa, chave_nfe)
                );

                CREATE TABLE IF NOT EXISTS notas_canceladas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cnpj_empresa TEXT NOT NULL,
                    chave_nfe TEXT NOT NULL,
                    modelo TEXT,
                    data_evento TEXT,
                    evento_tipo TEXT,
                    evento_seq TEXT,
                    evento_cstat TEXT,
                    evento_motivo TEXT,
                    nsu TEXT,
                    origem TEXT,
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    UNIQUE(cnpj_empresa, chave_nfe)
                );

                CREATE INDEX IF NOT EXISTS idx_notas_canceladas_cnpj_chave
                    ON notas_canceladas(cnpj_empresa, chave_nfe);

                CREATE TABLE IF NOT EXISTS log_execucao (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cnpj TEXT,
                    operacao TEXT NOT NULL,
                    status TEXT NOT NULL,
                    mensagem TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            self.conn.commit()
        self._migrar_schema()

    def _migrar_schema(self) -> None:
        with self._lock:
            cols = {row[1] for row in self.conn.execute("PRAGMA table_info(clientes)").fetchall()}
            if "senha_certificado" not in cols:
                self.conn.execute("ALTER TABLE clientes ADD COLUMN senha_certificado TEXT NOT NULL DEFAULT ''")

            # V8.1: carga inicial histórica. Para bancos existentes, adiciona como concluída
            # para não reprocessar todas as empresas sem intenção. Empresas novas entram como pendentes.
            cols = {row[1] for row in self.conn.execute("PRAGMA table_info(clientes)").fetchall()}
            if "data_inicio_historico" not in cols:
                self.conn.execute("ALTER TABLE clientes ADD COLUMN data_inicio_historico TEXT NOT NULL DEFAULT '2026-01-01'")
            if "carga_inicial_status" not in cols:
                self.conn.execute("ALTER TABLE clientes ADD COLUMN carga_inicial_status TEXT NOT NULL DEFAULT 'concluida'")
            if "carga_inicial_inicio" not in cols:
                self.conn.execute("ALTER TABLE clientes ADD COLUMN carga_inicial_inicio TEXT")
            if "carga_inicial_fim" not in cols:
                self.conn.execute("ALTER TABLE clientes ADD COLUMN carga_inicial_fim TEXT")

            doc_cols = {row[1] for row in self.conn.execute("PRAGMA table_info(documentos)").fetchall()}
            required = {
                "chave_emit_cnpj": "TEXT",
                "modelo": "TEXT",
                "serie": "TEXT",
                "numero": "TEXT",
                "valor_total": "TEXT",
                "evento_tipo": "TEXT",
                "evento_seq": "TEXT",
                "justificativa": "TEXT",
            }
            for col, col_type in required.items():
                if col not in doc_cols:
                    self.conn.execute(f"ALTER TABLE documentos ADD COLUMN {col} {col_type}")

            # V8.6: add protocolo column to pendencias_manifestacao if not exists
            pend_cols = {row[1] for row in self.conn.execute("PRAGMA table_info(pendencias_manifestacao)").fetchall()}
            if "protocolo" not in pend_cols:
                self.conn.execute("ALTER TABLE pendencias_manifestacao ADD COLUMN protocolo TEXT")

            self.conn.commit()

    def upsert_cliente(self, cliente: Cliente) -> None:
        senha_hash = hashlib.sha256(cliente.senha_certificado.encode("utf-8")).hexdigest()
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO clientes (cnpj, razao_social, caminho_certificado_pfx, senha_certificado, senha_hash, uf, created_at, data_inicio_historico, carga_inicial_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pendente')
                ON CONFLICT(cnpj) DO UPDATE SET
                    razao_social=excluded.razao_social,
                    caminho_certificado_pfx=excluded.caminho_certificado_pfx,
                    senha_certificado=excluded.senha_certificado,
                    senha_hash=excluded.senha_hash,
                    uf=excluded.uf,
                    data_inicio_historico=COALESCE(NULLIF(excluded.data_inicio_historico, ''), clientes.data_inicio_historico)
                """,
                (
                    cliente.cnpj,
                    cliente.razao_social,
                    cliente.caminho_certificado_pfx,
                    cliente.senha_certificado,
                    senha_hash,
                    cliente.uf,
                    datetime.utcnow().isoformat(),
                    getattr(cliente, "data_inicio_historico", "2026-01-01") or "2026-01-01",
                ),
            )
            self.conn.commit()

    def get_ult_nsu(self, cnpj: str, tipo: str) -> str:
        with self._lock:
            row = self.conn.execute("SELECT ult_nsu FROM controle_nsu WHERE cnpj=? AND tipo=?", (cnpj, tipo)).fetchone()
        return row["ult_nsu"] if row else "0"

    def set_ult_nsu(self, cnpj: str, tipo: str, ult_nsu: str) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO controle_nsu (cnpj, tipo, ult_nsu, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cnpj, tipo) DO UPDATE SET ult_nsu=excluded.ult_nsu, updated_at=excluded.updated_at
                """,
                (cnpj, tipo, str(ult_nsu).zfill(15), datetime.utcnow().isoformat()),
            )
            self.conn.commit()

    def documento_completo_existe(self, cnpj: str, chave: str) -> bool:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT 1 FROM documentos
                WHERE cnpj_cliente=? AND chave=? AND status='salvo'
                  AND classificacao IN ('entradas_xml_completo','saidas_xml_completo')
                LIMIT 1
                """,
                (cnpj, chave),
            ).fetchone()
        return row is not None

    def documento_salvo_existe(self, cnpj: str, chave: str, classificacao: str) -> bool:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT 1 FROM documentos
                WHERE cnpj_cliente=? AND chave=? AND classificacao=? AND status='salvo'
                LIMIT 1
                """,
                (cnpj, chave, classificacao),
            ).fetchone()
        return row is not None

    def evento_salvo_existe(self, cnpj: str, chave: str, classificacao: str, evento_tipo: str, evento_seq: str) -> bool:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT 1 FROM documentos
                WHERE cnpj_cliente=? AND chave=? AND classificacao=? AND status='salvo'
                  AND COALESCE(evento_tipo,'')=COALESCE(?, '')
                  AND COALESCE(evento_seq,'')=COALESCE(?, '')
                LIMIT 1
                """,
                (cnpj, chave, classificacao, evento_tipo or "", evento_seq or ""),
            ).fetchone()
        return row is not None

    def buscar_resumo_pendente(self, cnpj: str, chave: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT * FROM documentos
                WHERE cnpj_cliente=? AND chave=? AND classificacao='entradas_resumo_pendente' AND status='salvo'
                ORDER BY id DESC LIMIT 1
                """,
                (cnpj, chave),
            ).fetchone()
        return dict(row) if row else None

    def marcar_documento_status(self, doc_id: int, status: str, justificativa: str | None = None, caminho_arquivo: str | None = None) -> None:
        with self._lock:
            self.conn.execute(
                """
                UPDATE documentos
                SET status=?, justificativa=COALESCE(?, justificativa), caminho_arquivo=COALESCE(?, caminho_arquivo)
                WHERE id=?
                """,
                (status, justificativa, caminho_arquivo, doc_id),
            )
            self.conn.commit()

    def inserir_documento(self, info: dict[str, Any]) -> int:
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT INTO documentos (
                    cnpj_cliente, chave, nsu, schema, tipo_xml, classificacao, origem,
                    data_documento, emit_cnpj, dest_cnpj, chave_emit_cnpj, modelo, serie, numero,
                    valor_total, evento_tipo, evento_seq, caminho_arquivo, status, justificativa, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    info.get("cnpj_cliente"),
                    info.get("chave"),
                    info.get("nsu"),
                    info.get("schema"),
                    info.get("tipo_xml"),
                    info.get("classificacao"),
                    info.get("origem"),
                    info.get("data_documento"),
                    info.get("emit_cnpj"),
                    info.get("dest_cnpj"),
                    info.get("chave_emit_cnpj"),
                    info.get("modelo"),
                    info.get("serie"),
                    info.get("numero"),
                    info.get("valor_total"),
                    info.get("evento_tipo"),
                    info.get("evento_seq"),
                    info.get("caminho_arquivo"),
                    info.get("status", "salvo"),
                    info.get("justificativa"),
                    datetime.utcnow().isoformat(),
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def registrar_nota_cancelada(self, info: dict[str, Any]) -> bool:
        """Registra chave cancelada por evento tpEvento=110111.

        Retorna True quando inseriu nova ocorrência e False quando atualizou ocorrência existente.
        """
        now = datetime.utcnow().isoformat()
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT OR IGNORE INTO notas_canceladas (
                    cnpj_empresa, chave_nfe, modelo, data_evento, evento_tipo, evento_seq,
                    evento_cstat, evento_motivo, nsu, origem, criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    info.get("cnpj_empresa"),
                    info.get("chave_nfe"),
                    info.get("modelo"),
                    info.get("data_evento"),
                    info.get("evento_tipo"),
                    info.get("evento_seq"),
                    info.get("evento_cstat"),
                    info.get("evento_motivo"),
                    info.get("nsu"),
                    info.get("origem"),
                    now,
                    now,
                ),
            )
            if cur.rowcount == 0:
                self.conn.execute(
                    """
                    UPDATE notas_canceladas
                    SET modelo=COALESCE(?, modelo),
                        data_evento=COALESCE(?, data_evento),
                        evento_tipo=COALESCE(?, evento_tipo),
                        evento_seq=COALESCE(?, evento_seq),
                        evento_cstat=COALESCE(?, evento_cstat),
                        evento_motivo=COALESCE(?, evento_motivo),
                        nsu=COALESCE(?, nsu),
                        origem=COALESCE(?, origem),
                        atualizado_em=?
                    WHERE cnpj_empresa=? AND chave_nfe=?
                    """,
                    (
                        info.get("modelo"), info.get("data_evento"), info.get("evento_tipo"),
                        info.get("evento_seq"), info.get("evento_cstat"), info.get("evento_motivo"),
                        info.get("nsu"), info.get("origem"), now, info.get("cnpj_empresa"), info.get("chave_nfe"),
                    ),
                )
            self.conn.commit()
            return cur.rowcount > 0

    def nota_cancelada_existe(self, cnpj: str, chave: str) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT 1 FROM notas_canceladas WHERE cnpj_empresa=? AND chave_nfe=? LIMIT 1",
                (cnpj, chave),
            ).fetchone()
        return row is not None

    def buscar_documentos_completos_salvos_por_chave(self, cnpj: str, chave: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT * FROM documentos
                WHERE cnpj_cliente=? AND chave=? AND status='salvo'
                  AND classificacao IN ('entradas_xml_completo','saidas_xml_completo')
                ORDER BY id
                """,
                (cnpj, chave),
            ).fetchall()
        return [dict(r) for r in rows]

    def listar_chaves_canceladas_com_documento_salvo(self, cnpj: str | None = None) -> list[dict[str, Any]]:
        params: list[Any] = []
        filtro = ""
        if cnpj:
            filtro = " AND d.cnpj_cliente=?"
            params.append(cnpj)
        with self._lock:
            rows = self.conn.execute(
                f"""
                SELECT d.*, nc.evento_tipo AS cancel_evento_tipo, nc.evento_seq AS cancel_evento_seq,
                       nc.evento_cstat AS cancel_evento_cstat, nc.evento_motivo AS cancel_evento_motivo,
                       nc.data_evento AS cancel_data_evento
                FROM documentos d
                INNER JOIN notas_canceladas nc
                    ON nc.cnpj_empresa=d.cnpj_cliente AND nc.chave_nfe=d.chave
                WHERE d.status='salvo'
                  AND d.classificacao IN ('entradas_xml_completo','saidas_xml_completo')
                  {filtro}
                ORDER BY d.cnpj_cliente, d.chave
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]


    def manifestacao_exists(self, cnpj: str, chave: str, tipo_evento: str) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT 1 FROM manifestacoes WHERE cnpj=? AND chave=? AND tipo_evento=?", (cnpj, chave, tipo_evento)
            ).fetchone()
        return row is not None

    def insert_manifestacao(self, cnpj: str, chave: str, tipo_evento: str, protocolo: str | None, status: str) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO manifestacoes (cnpj, chave, tipo_evento, protocolo, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (cnpj, chave, tipo_evento, protocolo, status, datetime.utcnow().isoformat()),
            )
            self.conn.commit()

    def set_carga_inicial_status(self, cnpj: str, status: str, inicio: str | None = None, fim: str | None = None) -> None:
        with self._lock:
            self.conn.execute(
                """
                UPDATE clientes
                SET carga_inicial_status=?,
                    carga_inicial_inicio=COALESCE(?, carga_inicial_inicio),
                    carga_inicial_fim=COALESCE(?, carga_inicial_fim)
                WHERE cnpj=?
                """,
                (status, inicio, fim, cnpj),
            )
            self.conn.commit()

    def marcar_carga_inicial_pendente(self, cnpj: str, data_inicio: str = "2026-01-01") -> None:
        with self._lock:
            self.conn.execute(
                """
                UPDATE clientes
                SET carga_inicial_status='pendente', data_inicio_historico=?, carga_inicial_inicio=NULL, carga_inicial_fim=NULL
                WHERE cnpj=?
                """,
                (data_inicio, cnpj),
            )
            self.conn.commit()

    def upsert_pendencia_manifestacao(self, info: dict[str, Any]) -> bool:
        """Registra resNFe como pendência operacional, sem salvar em downloads.

        Retorna True se inseriu nova pendência; False se já existia.
        """
        now = datetime.utcnow().isoformat()
        with self._lock:
            cur = self.conn.execute(
                """
                INSERT OR IGNORE INTO pendencias_manifestacao (
                    cnpj_empresa, chave_nfe, modelo, data_emissao, cnpj_emitente,
                    cnpj_destinatario, valor_total, origem, status, nsu, motivo,
                    criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    info.get("cnpj_empresa"),
                    info.get("chave_nfe"),
                    info.get("modelo"),
                    info.get("data_emissao"),
                    info.get("cnpj_emitente"),
                    info.get("cnpj_destinatario"),
                    info.get("valor_total"),
                    info.get("origem", "distribuicao_dfe"),
                    info.get("status", "pendente"),
                    info.get("nsu"),
                    info.get("motivo"),
                    now,
                    now,
                ),
            )
            if cur.rowcount == 0:
                self.conn.execute(
                    """
                    UPDATE pendencias_manifestacao
                    SET atualizado_em=?, nsu=COALESCE(?, nsu), motivo=COALESCE(?, motivo)
                    WHERE cnpj_empresa=? AND chave_nfe=?
                    """,
                    (now, info.get("nsu"), info.get("motivo"), info.get("cnpj_empresa"), info.get("chave_nfe")),
                )
            self.conn.commit()
            return cur.rowcount > 0

    def count_pendencias_manifestacao(self, cnpj: str | None = None) -> int:
        with self._lock:
            if cnpj:
                row = self.conn.execute(
                    "SELECT COUNT(*) AS total FROM pendencias_manifestacao WHERE cnpj_empresa=? AND status='pendente'",
                    (cnpj,),
                ).fetchone()
            else:
                row = self.conn.execute("SELECT COUNT(*) AS total FROM pendencias_manifestacao WHERE status='pendente'").fetchone()
        return int(row["total"] if row else 0)

    def registrar_bloqueio_sefaz(
        self,
        cnpj: str,
        cstat: str,
        motivo: str,
        ult_nsu: str | None = None,
        max_nsu: str | None = None,
        minutos: int = 65,
    ) -> str:
        """Registra bloqueio temporário SEFAZ por consumo indevido.

        V8.2: ao receber cStat 656, o sistema não insiste. Ele marca a
        empresa como bloqueada até um horário futuro e pula automaticamente
        as próximas execuções até vencer o bloqueio.
        """
        now = datetime.utcnow()
        bloqueado_ate = (now + timedelta(minutes=max(1, minutos))).isoformat()
        cnpj = "".join(filter(str.isdigit, str(cnpj))).zfill(14)
        ult_nsu_fmt = str(ult_nsu or "0").zfill(15)
        max_nsu_fmt = str(max_nsu or "0").zfill(15)
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO controle_bloqueios_sefaz (
                    cnpj, cstat, motivo, ult_nsu, max_nsu, bloqueado_ate,
                    ativo, criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(cnpj) DO UPDATE SET
                    cstat=excluded.cstat,
                    motivo=excluded.motivo,
                    ult_nsu=excluded.ult_nsu,
                    max_nsu=excluded.max_nsu,
                    bloqueado_ate=excluded.bloqueado_ate,
                    ativo=1,
                    atualizado_em=excluded.atualizado_em
                """,
                (cnpj, str(cstat), str(motivo or ""), ult_nsu_fmt, max_nsu_fmt, bloqueado_ate, now.isoformat(), now.isoformat()),
            )
            self.conn.commit()
        return bloqueado_ate

    def get_bloqueio_sefaz_ativo(self, cnpj: str) -> dict[str, Any] | None:
        cnpj = "".join(filter(str.isdigit, str(cnpj))).zfill(14)
        now = datetime.utcnow().isoformat()
        with self._lock:
            row = self.conn.execute(
                """
                SELECT * FROM controle_bloqueios_sefaz
                WHERE cnpj=? AND ativo=1
                LIMIT 1
                """,
                (cnpj,),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            if str(data.get("bloqueado_ate") or "") <= now:
                self.conn.execute(
                    """
                    UPDATE controle_bloqueios_sefaz
                    SET ativo=0, atualizado_em=?
                    WHERE cnpj=?
                    """,
                    (now, cnpj),
                )
                self.conn.commit()
                return None
            return data

    def limpar_bloqueio_sefaz(self, cnpj: str) -> None:
        cnpj = "".join(filter(str.isdigit, str(cnpj))).zfill(14)
        with self._lock:
            self.conn.execute(
                """
                UPDATE controle_bloqueios_sefaz
                SET ativo=0, atualizado_em=?
                WHERE cnpj=?
                """,
                (datetime.utcnow().isoformat(), cnpj),
            )
            self.conn.commit()

    def listar_bloqueios_sefaz_ativos(self) -> list[dict[str, Any]]:
        now = datetime.utcnow().isoformat()
        with self._lock:
            self.conn.execute(
                """
                UPDATE controle_bloqueios_sefaz
                SET ativo=0, atualizado_em=?
                WHERE ativo=1 AND bloqueado_ate<=?
                """,
                (now, now),
            )
            rows = self.conn.execute(
                """
                SELECT b.*, c.razao_social
                FROM controle_bloqueios_sefaz b
                LEFT JOIN clientes c ON c.cnpj=b.cnpj
                WHERE b.ativo=1
                ORDER BY b.bloqueado_ate
                """
            ).fetchall()
            self.conn.commit()
        return [dict(r) for r in rows]

    def count_bloqueios_sefaz_ativos(self) -> int:
        return len(self.listar_bloqueios_sefaz_ativos())

    def log(self, cnpj: str | None, operacao: str, status: str, mensagem: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO log_execucao (cnpj, operacao, status, mensagem, created_at) VALUES (?, ?, ?, ?, ?)",
                (cnpj, operacao, status, mensagem, datetime.utcnow().isoformat()),
            )
            self.conn.commit()

    def fetch_clientes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM clientes ORDER BY razao_social").fetchall()
        return [dict(r) for r in rows]

    def listar_pendencias_manifestacao(
        self,
        cnpj: str | None = None,
        status: str | None = None,
        cnpj_emitente: str | None = None,
        competencia: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """List pendencias_manifestacao with optional filters.

        Args:
            cnpj: filter by cnpj_empresa.
            status: filter by status (e.g. 'pendente', 'manifestado', 'resolvida').
            cnpj_emitente: filter by cnpj_emitente.
            competencia: filter by month/year in format 'MM-AAAA' (matches data_emissao).
            limit: maximum number of rows to return (default 500).

        Returns:
            List of dicts, most recent first, joined with clientes.razao_social.
        """
        conditions: list[str] = []
        params: list[Any] = []

        if cnpj:
            conditions.append("p.cnpj_empresa=?")
            params.append(cnpj)
        if status and status.lower() != "todos":
            conditions.append("p.status=?")
            params.append(status)
        if cnpj_emitente:
            conditions.append("p.cnpj_emitente=?")
            params.append(cnpj_emitente)
        if competencia:
            # competencia format: MM-AAAA → data_emissao starts with AAAA-MM
            try:
                parts = competencia.split("-")
                if len(parts) == 2:
                    mm, aaaa = parts[0].zfill(2), parts[1]
                    prefix = f"{aaaa}-{mm}"
                    conditions.append("p.data_emissao LIKE ?")
                    params.append(f"{prefix}%")
            except Exception:
                pass

        where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        params.append(limit)

        with self._lock:
            rows = self.conn.execute(
                f"""
                SELECT p.*, c.razao_social
                FROM pendencias_manifestacao p
                LEFT JOIN clientes c ON c.cnpj = p.cnpj_empresa
                {where_clause}
                ORDER BY p.atualizado_em DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def atualizar_pendencia_status(
        self,
        cnpj_empresa: str,
        chave_nfe: str,
        status: str,
        motivo: str | None = None,
        protocolo: str | None = None,
    ) -> None:
        """Update pendencias_manifestacao status, motivo, atualizado_em, and protocolo.

        Args:
            cnpj_empresa: CNPJ of the company.
            chave_nfe: NF-e access key (44 digits).
            status: new status value.
            motivo: optional reason/description.
            protocolo: optional protocol number (stored in protocolo column if provided).
        """
        now = datetime.utcnow().isoformat()
        with self._lock:
            if protocolo is not None:
                self.conn.execute(
                    """
                    UPDATE pendencias_manifestacao
                    SET status=?, motivo=COALESCE(?, motivo), protocolo=?, atualizado_em=?
                    WHERE cnpj_empresa=? AND chave_nfe=?
                    """,
                    (status, motivo, protocolo, now, cnpj_empresa, chave_nfe),
                )
            else:
                self.conn.execute(
                    """
                    UPDATE pendencias_manifestacao
                    SET status=?, motivo=COALESCE(?, motivo), atualizado_em=?
                    WHERE cnpj_empresa=? AND chave_nfe=?
                    """,
                    (status, motivo, now, cnpj_empresa, chave_nfe),
                )
            self.conn.commit()
