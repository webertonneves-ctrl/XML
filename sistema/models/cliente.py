from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Cliente:
    razao_social: str
    cnpj: str
    caminho_certificado_pfx: str
    senha_certificado: str
    uf: str
    data_inicio_historico: str = "2026-01-01"
