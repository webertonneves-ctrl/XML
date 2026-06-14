from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.db_handler import DBHandler  # noqa: E402
from core.xml_classifier import normalizar_cnpj  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Ajusta manualmente o ultNSU salvo para um CNPJ.")
    parser.add_argument("--cnpj", required=True, help="CNPJ da empresa")
    parser.add_argument("--nsu", required=True, help="Último NSU a salvar, ex.: 14605")
    parser.add_argument("--db", default=str(ROOT / "database" / "nfe_downloader.db"), help="Caminho do banco SQLite")
    args = parser.parse_args()

    cnpj = normalizar_cnpj(args.cnpj)
    nsu = str(args.nsu).strip().zfill(15)
    db = DBHandler(Path(args.db))
    antigo = db.get_ult_nsu(cnpj, "distribuicao")
    db.set_ult_nsu(cnpj, "distribuicao", nsu)
    print("NSU atualizado com sucesso.")
    print(f"CNPJ: {cnpj}")
    print(f"Anterior: {str(antigo).zfill(15)}")
    print(f"Novo:     {nsu}")


if __name__ == "__main__":
    main()
