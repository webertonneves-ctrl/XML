from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


def only_digits(v: str) -> str:
    return ''.join(ch for ch in str(v or '') if ch.isdigit())


def sanitize(v: str) -> str:
    bad = '<>:"/\\|?*'
    out = ''.join('_' if ch in bad else ch for ch in str(v or ''))
    return '_'.join(out.split())[:100] or 'SEM_NOME'


def mes_label(data_texto: str | None, fallback_path: Path | None = None) -> str:
    if data_texto:
        try:
            dt = datetime.fromisoformat(str(data_texto).replace('Z', '+00:00'))
            return f'{dt.month:02d}-{dt.year}'
        except Exception:
            pass
    if fallback_path:
        for part in fallback_path.parts:
            if len(part) == 7 and part[2] == '-' and part[:2].isdigit() and part[3:].isdigit():
                return part
    return 'SEM_DATA'


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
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
        """
    )
    conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description='Reprocessa eventos de cancelamento ja registrados e remove XMLs cancelados das pastas finais.')
    parser.add_argument('--base', default='.', help='Pasta raiz do sistema')
    parser.add_argument('--cnpj', default='', help='Opcional: processa somente um CNPJ')
    parser.add_argument('--dry-run', action='store_true', help='Simula sem mover/alterar')
    args = parser.parse_args()

    base = Path(args.base).resolve()
    db_path = base / 'database' / 'nfe_downloader.db'
    if not db_path.exists():
        print(f'Banco nao encontrado: {db_path}')
        return 1

    filtro_cnpj = only_digits(args.cnpj)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_schema(conn)

    where = "WHERE COALESCE(evento_tipo,'')='110111'"
    params: list[str] = []
    if filtro_cnpj:
        where += ' AND cnpj_cliente=?'
        params.append(filtro_cnpj.zfill(14))

    eventos = conn.execute(
        f"""
        SELECT * FROM documentos
        {where}
        ORDER BY cnpj_cliente, chave, id
        """,
        params,
    ).fetchall()

    print('====================================================')
    print(' REPROCESSAR CANCELADAS - NF-e Downloader V8.3')
    print('====================================================')
    print(f'Banco: {db_path}')
    print(f'Eventos de cancelamento encontrados: {len(eventos)}')
    if args.dry_run:
        print('MODO SIMULACAO: nada sera movido/alterado.')

    registrados = 0
    movidos = 0
    ja_cancelados = 0
    now = datetime.utcnow().isoformat()

    for ev in eventos:
        cnpj = ev['cnpj_cliente']
        chave = ev['chave']
        if not chave:
            continue
        modelo = ev['modelo'] or (chave[20:22] if len(chave) >= 22 else '')

        if not args.dry_run:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO notas_canceladas (
                    cnpj_empresa, chave_nfe, modelo, data_evento, evento_tipo, evento_seq,
                    evento_cstat, evento_motivo, nsu, origem, criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cnpj, chave, modelo, ev['data_documento'], ev['evento_tipo'], ev['evento_seq'],
                    '', ev['justificativa'] or '', ev['nsu'], ev['origem'], now, now,
                ),
            )
            if cur.rowcount:
                registrados += 1

        docs = conn.execute(
            """
            SELECT d.*, c.razao_social
            FROM documentos d
            LEFT JOIN clientes c ON c.cnpj=d.cnpj_cliente
            WHERE d.cnpj_cliente=? AND d.chave=? AND d.status='salvo'
              AND d.classificacao IN ('entradas_xml_completo','saidas_xml_completo')
            """,
            (cnpj, chave),
        ).fetchall()

        for doc in docs:
            old = Path(doc['caminho_arquivo'] or '')
            if str(doc['status']) == 'cancelado':
                ja_cancelados += 1
                continue
            new_path_str = str(old)
            if old.exists():
                label = mes_label(doc['data_documento'], old)
                nome_emp = sanitize(doc['razao_social'] or cnpj)
                destino = base / 'downloads' / '_canceladas_ignoradas' / f'{nome_emp}_{cnpj}' / label
                new = destino / old.name
                print(f'MOVER: {old} -> {new}')
                if not args.dry_run:
                    destino.mkdir(parents=True, exist_ok=True)
                    if new.exists():
                        new = destino / f'{new.stem}_{int(datetime.utcnow().timestamp())}{new.suffix}'
                    shutil.move(str(old), str(new))
                    new_path_str = str(new)
                    movidos += 1
            else:
                print(f'ARQUIVO NAO ENCONTRADO, marcando cancelado no banco: {old}')

            if not args.dry_run:
                conn.execute(
                    """
                    UPDATE documentos
                    SET status='cancelado', justificativa=?, caminho_arquivo=?
                    WHERE id=?
                    """,
                    ('XML completo removido das pastas finais por evento de cancelamento tpEvento=110111.', new_path_str, doc['id']),
                )

    if not args.dry_run:
        conn.commit()

    print('----------------------------------------------------')
    print(f'Cancelamentos registrados: {registrados}')
    print(f'XMLs completos movidos:    {movidos}')
    print(f'Ja cancelados:             {ja_cancelados}')
    print('Finalizado.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
