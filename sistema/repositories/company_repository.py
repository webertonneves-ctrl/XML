from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from database.db_handler import DBHandler
from models.cliente import Cliente
from core.xml_classifier import normalizar_cnpj


COLUNAS_OBRIGATORIAS = ["Razao_Social", "CNPJ", "Caminho_Certificado_PFX", "Senha_Certificado", "UF"]
COLUNAS_OPCIONAIS = ["Data_Inicio_Historico"]


@dataclass
class ImportResult:
    sucesso: int
    falhas: list[str]


class CompanyRepository:
    def __init__(self, db_path: Path = Path("database/nfe_downloader.db")) -> None:
        self.db = DBHandler(db_path)

    def list_companies(self) -> list[dict[str, Any]]:
        return self.db.fetch_clientes()

    def count_companies(self) -> int:
        return len(self.list_companies())

    def count_bloqueios_sefaz_ativos(self) -> int:
        return self.db.count_bloqueios_sefaz_ativos()

    def get_company(self, cnpj: str) -> dict[str, Any] | None:
        cnpj = normalizar_cnpj(cnpj)
        for item in self.list_companies():
            if item["cnpj"] == cnpj:
                return item
        return None

    def save_company(self, razao_social: str, cnpj: str, caminho_certificado_pfx: str, senha_certificado: str, uf: str, data_inicio_historico: str = "2026-01-01") -> None:
        cliente = Cliente(
            razao_social=str(razao_social).strip(),
            cnpj=normalizar_cnpj(cnpj),
            caminho_certificado_pfx=str(caminho_certificado_pfx).strip(),
            senha_certificado=str(senha_certificado).strip(),
            uf=str(uf).strip().upper(),
            data_inicio_historico=str(data_inicio_historico or "2026-01-01").strip() or "2026-01-01",
        )
        self._validate_cliente(cliente)
        self.db.upsert_cliente(cliente)

    def delete_company(self, cnpj: str) -> None:
        cnpj = normalizar_cnpj(cnpj)
        with self.db._lock:
            self.db.conn.execute("DELETE FROM clientes WHERE cnpj=?", (cnpj,))
            self.db.conn.commit()

    def marcar_carga_inicial_pendente(self, cnpj: str, data_inicio: str = "2026-01-01") -> None:
        self.db.marcar_carga_inicial_pendente(normalizar_cnpj(cnpj), data_inicio)

    def import_excel(self, excel_path: Path) -> ImportResult:
        excel_path = Path(excel_path)
        if not excel_path.exists():
            raise FileNotFoundError(f"Planilha não encontrada: {excel_path}")
        df = pd.read_excel(excel_path)
        faltantes = [c for c in COLUNAS_OBRIGATORIAS if c not in df.columns]
        if faltantes:
            raise ValueError(f"Planilha sem colunas obrigatórias: {faltantes}")

        sucesso = 0
        falhas: list[str] = []
        for idx, row in df.iterrows():
            linha = idx + 2
            try:
                cliente = Cliente(
                    razao_social=str(row.get("Razao_Social", "")).strip(),
                    cnpj=normalizar_cnpj(row.get("CNPJ", "")),
                    caminho_certificado_pfx=str(row.get("Caminho_Certificado_PFX", "")).strip(),
                    senha_certificado=str(row.get("Senha_Certificado", "")).strip(),
                    uf=str(row.get("UF", "")).strip().upper(),
                    data_inicio_historico=str(row.get("Data_Inicio_Historico", "2026-01-01")).strip() or "2026-01-01",
                )
                self._validate_cliente(cliente)
                self.db.upsert_cliente(cliente)
                sucesso += 1
            except Exception as exc:
                falhas.append(f"Linha {linha}: {exc}")
        return ImportResult(sucesso=sucesso, falhas=falhas)

    def _validate_cliente(self, cliente: Cliente) -> None:
        if not cliente.razao_social:
            raise ValueError("Razão Social vazia")
        if len(cliente.cnpj) != 14 or cliente.cnpj == "00000000000000":
            raise ValueError(f"CNPJ inválido: {cliente.cnpj!r}")
        if not cliente.caminho_certificado_pfx:
            raise ValueError("Caminho do certificado vazio")
        if not cliente.senha_certificado:
            raise ValueError("Senha do certificado vazia")
        if len(cliente.uf) != 2:
            raise ValueError(f"UF inválida: {cliente.uf!r}")
