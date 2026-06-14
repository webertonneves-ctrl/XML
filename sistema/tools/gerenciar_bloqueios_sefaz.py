from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
sys.path.insert(0, str(ROOT))

from database.db_handler import DBHandler  # noqa: E402
from core.xml_classifier import normalizar_cnpj  # noqa: E402


def fmt_dt(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(str(value)).strftime("%d/%m/%Y %H:%M:%S UTC")
    except Exception:
        return str(value)


def main() -> int:
    db_path = ROOT / "database" / "nfe_downloader.db"
    print("====================================================")
    print(" GERENCIAR BLOQUEIOS SEFAZ - NF-e Downloader V8.2")
    print("====================================================")
    print(f"Pasta do sistema: {ROOT}")
    print(f"Banco:            {db_path}")
    print()

    if not db_path.exists():
        print("ERRO: banco nao encontrado.")
        return 1

    db = DBHandler(db_path)

    while True:
        bloqueios = db.listar_bloqueios_sefaz_ativos()
        print("Bloqueios ativos:", len(bloqueios))
        if bloqueios:
            for i, b in enumerate(bloqueios, start=1):
                print(f"{i:02d}. {b.get('cnpj')} | {b.get('razao_social') or ''} | ate {fmt_dt(b.get('bloqueado_ate'))}")
                print(f"    cStat={b.get('cstat')} ultNSU={b.get('ult_nsu')} motivo={b.get('motivo')}")
        print()
        print("1 - Atualizar lista")
        print("2 - Liberar bloqueio de UMA empresa")
        print("3 - Liberar TODOS os bloqueios locais")
        print("0 - Sair")
        op = input("Escolha: ").strip()
        if op == "0":
            return 0
        if op == "1":
            print()
            continue
        if op == "2":
            cnpj = normalizar_cnpj(input("CNPJ: ").strip())
            if len(cnpj) != 14 or cnpj == "00000000000000":
                print("CNPJ invalido.\n")
                continue
            db.limpar_bloqueio_sefaz(cnpj)
            print(f"Bloqueio local liberado para {cnpj}.\n")
            continue
        if op == "3":
            conf = input("Digite CONFIRMAR para liberar TODOS os bloqueios locais: ").strip().upper()
            if conf == "CONFIRMAR":
                for b in db.listar_bloqueios_sefaz_ativos():
                    db.limpar_bloqueio_sefaz(b["cnpj"])
                print("Todos os bloqueios locais foram liberados.\n")
            else:
                print("Operacao cancelada.\n")
            continue
        print("Opcao invalida.\n")


if __name__ == "__main__":
    raise SystemExit(main())
