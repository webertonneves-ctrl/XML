# -*- coding: utf-8 -*-
"""
Ferramenta segura para zerar/reprocessar NSU no NF-e Downloader.

Compatível com o banco atual do projeto:
- clientes
- controle_nsu
- documentos
- manifestacoes
- log_execucao

Não apaga XMLs físicos da pasta downloads.
Cria backup automático do banco antes de qualquer alteração.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

DB_RELATIVE = Path("database") / "nfe_downloader.db"


def only_digits(value: object) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def normalize_path(value: str | None) -> Path:
    raw = str(value or os.getcwd()).strip()
    # Corrige o erro gerado por BAT com argumento terminando em barra: C:\pasta\"
    raw = raw.strip().strip('"').strip("'").strip()
    while raw.endswith('"') or raw.endswith("'"):
        raw = raw[:-1].strip()
    return Path(raw).resolve()


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (table,)
    ).fetchone()
    return row is not None


def get_clientes(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    if not table_exists(conn, "clientes"):
        return []
    return conn.execute(
        "SELECT cnpj, razao_social, uf FROM clientes ORDER BY razao_social, cnpj"
    ).fetchall()


def get_controle_nsu(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    if not table_exists(conn, "controle_nsu"):
        return []
    return conn.execute(
        "SELECT cnpj, tipo, ult_nsu, updated_at FROM controle_nsu ORDER BY cnpj, tipo"
    ).fetchall()


def show_state(conn: sqlite3.Connection) -> None:
    print("\nEmpresas cadastradas:")
    clientes = get_clientes(conn)
    if not clientes:
        print("  Nenhuma empresa cadastrada na tabela clientes.")
    else:
        for row in clientes:
            print(f"  {row['cnpj']} | {row['razao_social']} | UF={row['uf']}")

    print("\nControle NSU atual:")
    nsus = get_controle_nsu(conn)
    if not nsus:
        print("  Nenhum controle NSU encontrado.")
    else:
        for row in nsus:
            print(f"  {row['cnpj']} | tipo={row['tipo']} | ult_nsu={row['ult_nsu']} | atualizado={row['updated_at']}")

    if table_exists(conn, "documentos"):
        print("\nResumo de documentos gravados no banco:")
        rows = conn.execute(
            """
            SELECT cnpj_cliente, classificacao, status, COUNT(*) qtd
            FROM documentos
            GROUP BY cnpj_cliente, classificacao, status
            ORDER BY cnpj_cliente, classificacao, status
            """
        ).fetchall()
        if rows:
            for r in rows:
                print(f"  {r['cnpj_cliente']} | {r['classificacao']} | {r['status']} | {r['qtd']}")
        else:
            print("  Nenhum documento registrado.")


def make_backup(db_path: Path) -> Path:
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"nfe_downloader_antes_zerar_nsu_{stamp}.db"
    shutil.copy2(db_path, backup_path)
    return backup_path


def ensure_controle_rows(conn: sqlite3.Connection, cnpjs: Iterable[str]) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    for cnpj in cnpjs:
        conn.execute(
            """
            INSERT OR IGNORE INTO controle_nsu (cnpj, tipo, ult_nsu, updated_at)
            VALUES (?, 'distribuicao', '0', ?)
            """,
            (cnpj, now),
        )


def zerar_nsu(conn: sqlite3.Connection, cnpjs: list[str]) -> int:
    if not table_exists(conn, "controle_nsu"):
        raise RuntimeError("Tabela controle_nsu nao existe no banco atual.")
    ensure_controle_rows(conn, cnpjs)
    now = datetime.now().isoformat(timespec="seconds")
    placeholders = ",".join("?" for _ in cnpjs)
    sql = f"""
        UPDATE controle_nsu
        SET ult_nsu='0', updated_at=?
        WHERE tipo='distribuicao' AND cnpj IN ({placeholders})
    """
    cur = conn.execute(sql, [now] + cnpjs)
    return int(cur.rowcount or 0)


def limpar_indice_documentos(conn: sqlite3.Connection, cnpjs: list[str]) -> dict[str, int]:
    """
    Remove apenas o histórico/indexação no banco para permitir reprocessamento físico.
    Não apaga arquivos XML da pasta downloads.
    """
    result: dict[str, int] = {}
    placeholders = ",".join("?" for _ in cnpjs)

    if table_exists(conn, "documentos"):
        cur = conn.execute(f"DELETE FROM documentos WHERE cnpj_cliente IN ({placeholders})", cnpjs)
        result["documentos"] = int(cur.rowcount or 0)

    if table_exists(conn, "manifestacoes"):
        cur = conn.execute(f"DELETE FROM manifestacoes WHERE cnpj IN ({placeholders})", cnpjs)
        result["manifestacoes"] = int(cur.rowcount or 0)

    if table_exists(conn, "log_execucao"):
        cur = conn.execute(f"DELETE FROM log_execucao WHERE cnpj IN ({placeholders})", cnpjs)
        result["log_execucao"] = int(cur.rowcount or 0)

    return result


def ask_confirm(text: str) -> bool:
    print("\nATENCAO:")
    print(text)
    print("- Sera criado backup automatico do banco antes da alteracao.")
    print("- Zerar NSU pode gerar cStat 656 se a SEFAZ tiver sido consultada recentemente.")
    print("- XMLs fisicos em downloads NAO serao apagados por esta ferramenta.")
    confirm = input("\nDigite CONFIRMAR para prosseguir: ").strip().upper()
    return confirm == "CONFIRMAR"


def choose_cnpj(conn: sqlite3.Connection) -> list[str] | None:
    cnpj = only_digits(input("Informe o CNPJ com 14 digitos: ").strip())
    if len(cnpj) != 14:
        print("ERRO: CNPJ invalido.")
        return None
    if table_exists(conn, "clientes"):
        row = conn.execute("SELECT cnpj FROM clientes WHERE cnpj=?", (cnpj,)).fetchone()
        if row is None:
            print("AVISO: CNPJ nao encontrado em clientes. Mesmo assim e possivel mexer no controle, se existir.")
    return [cnpj]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zerar NSU do NF-e Downloader")
    parser.add_argument("--base", default=os.getcwd(), help="Pasta raiz do sistema")
    parser.add_argument("--db", default="", help="Caminho direto do nfe_downloader.db, opcional")
    args = parser.parse_args(argv)

    base = normalize_path(args.base)
    db_path = normalize_path(args.db) if args.db else (base / DB_RELATIVE)

    print("====================================================")
    print(" ZERAR NSU - NF-e Downloader")
    print("====================================================")
    print(f"Pasta do sistema: {base}")
    print(f"Banco esperado:   {db_path}")

    if not db_path.exists():
        print("\nERRO: banco nao encontrado neste caminho.")
        print("Confirme se o arquivo existe em:")
        print(f"  {db_path}")
        typed = input("\nInforme o caminho completo do .db ou Enter para sair: ").strip().strip('"')
        if not typed:
            return 1
        db_path = normalize_path(typed)
        if not db_path.exists():
            print("ERRO: banco informado nao existe.")
            return 1

    conn = connect(db_path)
    try:
        if not table_exists(conn, "controle_nsu"):
            print("ERRO: este banco nao tem a tabela controle_nsu. Nao parece ser o banco atual do sistema.")
            return 2

        show_state(conn)

        print("\nEscolha uma opcao:")
        print("1 - Apenas mostrar estado atual e sair")
        print("2 - Zerar NSU de TODAS as empresas")
        print("3 - Zerar NSU de UMA empresa pelo CNPJ")
        print("4 - TESTE COMPLETO: zerar NSU + limpar indice de documentos de TODAS")
        print("5 - TESTE COMPLETO: zerar NSU + limpar indice de documentos de UMA empresa")
        print("\nObs.: opcoes 4/5 nao apagam XMLs fisicos; apenas limpam o historico no banco para permitir reprocessar/salvar novamente.")
        opt = input("Opcao: ").strip()

        if opt in {"", "1"}:
            print("Nenhuma alteracao realizada.")
            return 0

        clientes = get_clientes(conn)
        all_cnpjs = [row["cnpj"] for row in clientes]
        if not all_cnpjs:
            print("ERRO: nao ha empresas cadastradas na tabela clientes.")
            return 1

        limpar_docs = False
        if opt == "2":
            cnpjs = all_cnpjs
            confirm_text = "Sera zerado somente o ult_nsu de TODAS as empresas cadastradas."
        elif opt == "3":
            chosen = choose_cnpj(conn)
            if not chosen:
                return 1
            cnpjs = chosen
            confirm_text = f"Sera zerado somente o ult_nsu do CNPJ {cnpjs[0]}."
        elif opt == "4":
            cnpjs = all_cnpjs
            limpar_docs = True
            confirm_text = "Serao zerados os NSUs e removido o indice de documentos de TODAS as empresas no banco. Os XMLs fisicos serao preservados."
        elif opt == "5":
            chosen = choose_cnpj(conn)
            if not chosen:
                return 1
            cnpjs = chosen
            limpar_docs = True
            confirm_text = f"Sera zerado o NSU e removido o indice de documentos do CNPJ {cnpjs[0]} no banco. Os XMLs fisicos serao preservados."
        else:
            print("Opcao invalida.")
            return 1

        if not ask_confirm(confirm_text):
            print("Cancelado. Nenhuma alteracao realizada.")
            return 0

        conn.close()
        backup_path = make_backup(db_path)
        print(f"\nBackup criado: {backup_path}")

        conn2 = connect(db_path)
        try:
            conn2.execute("BEGIN")
            linhas_nsu = zerar_nsu(conn2, cnpjs)
            deleted = limpar_indice_documentos(conn2, cnpjs) if limpar_docs else {}
            conn2.commit()
        except Exception:
            conn2.rollback()
            raise
        finally:
            conn2.close()

        print("\nResultado:")
        print(f"- Empresas afetadas: {len(cnpjs)}")
        print(f"- Linhas controle_nsu atualizadas: {linhas_nsu}")
        if deleted:
            for table, count in deleted.items():
                print(f"- Registros removidos de {table}: {count}")
        print("\nConcluido.")
        print("\nRecomendacao para rebaixar fisicamente em pasta limpa:")
        print("1. Renomeie a pasta downloads para downloads_BACKUP_TESTE, se quiser separar o novo teste.")
        print("2. Aguarde pelo menos 1 hora desde a ultima consulta SEFAZ, para reduzir risco de cStat 656.")
        print("3. Rode o sistema novamente.")
        return 0
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
