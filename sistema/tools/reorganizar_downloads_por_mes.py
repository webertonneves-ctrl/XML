from __future__ import annotations

import argparse
import re
import shutil
import sqlite3
import sys
from collections import Counter
from pathlib import Path

# Permite rodar a partir da raiz do projeto.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.xml_classifier import XmlClassifier, normalizar_cnpj  # noqa: E402
from core.utils import ensure_dir  # noqa: E402

APP = "REORGANIZADOR_DOWNLOADS_POR_COMPETENCIA_V7_2"


def extrair_cnpj_da_pasta_empresa(path: Path) -> str:
    m = re.search(r"(\d{14})$", path.name)
    return m.group(1) if m else "00000000000000"


def data_competencia_chave_nfe(chave: str):
    digits = re.sub(r"\D", "", chave or "")
    if len(digits) < 6:
        return None
    aamm = digits[2:6]
    try:
        ano = 2000 + int(aamm[:2])
        mes = int(aamm[2:4])
        if not 1 <= mes <= 12:
            return None
        from datetime import datetime
        return datetime(ano, mes, 1)
    except Exception:
        return None


def data_referencia_contabil(info):
    # Evento: competência da NF-e original pela chave, não data do evento.
    try:
        if getattr(info, "is_evento", False):
            dt = data_competencia_chave_nfe(getattr(info, "chave", ""))
            if dt:
                return dt
    except Exception:
        pass
    return getattr(info, "data_documento", None)


def label_mes(dt) -> str:
    if dt is None:
        return "SEM_DATA"
    return f"{dt.month:02d}-{dt.year}"


def destino_sem_colisao(path: Path) -> Path:
    if not path.exists():
        return path
    i = 1
    while True:
        novo = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not novo.exists():
            return novo
        i += 1


def atualizar_db(db_path: Path, old_rel: Path, new_rel: Path, old_abs: Path, new_abs: Path) -> int:
    if not db_path.exists():
        return 0
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        # O sistema normalmente grava caminho relativo, mas alguns testes podem ter gravado absoluto.
        cur.execute(
            "UPDATE documentos SET caminho_arquivo=? WHERE caminho_arquivo=?",
            (str(new_rel), str(old_rel)),
        )
        count = cur.rowcount
        cur.execute(
            "UPDATE documentos SET caminho_arquivo=? WHERE caminho_arquivo=?",
            (str(new_abs), str(old_abs)),
        )
        count += cur.rowcount
        conn.commit()
        conn.close()
        return count
    except Exception:
        return 0


def reorganizar(downloads: Path, dry_run: bool = False, atualizar_banco: bool = True) -> Counter:
    cont = Counter()
    downloads = downloads.resolve()
    db_path = ROOT / "database" / "nfe_downloader.db"

    if not downloads.exists():
        raise FileNotFoundError(f"Pasta downloads não encontrada: {downloads}")

    for empresa_dir in sorted(downloads.iterdir()):
        if not empresa_dir.is_dir():
            continue
        todos_dir = empresa_dir / "TODOS_PERIODOS"
        if not todos_dir.exists():
            continue

        cnpj = extrair_cnpj_da_pasta_empresa(empresa_dir)
        for xml_path in sorted(todos_dir.rglob("*.xml")):
            cont["xml_lidos"] += 1
            try:
                rel_subpasta = xml_path.relative_to(todos_dir).parent
                conteudo = xml_path.read_bytes()
                info = XmlClassifier.classificar(conteudo, cnpj, schema="reorganizacao")
                mes = label_mes(data_referencia_contabil(info))
                destino_dir = empresa_dir / mes / rel_subpasta
                destino = destino_sem_colisao(destino_dir / xml_path.name)

                old_abs = xml_path.resolve()
                old_rel = xml_path.relative_to(ROOT) if xml_path.is_relative_to(ROOT) else xml_path
                new_abs = destino.resolve()
                new_rel = destino.relative_to(ROOT) if destino.is_relative_to(ROOT) else destino

                print(f"{xml_path} -> {destino}")
                cont[f"mes_{mes}"] += 1
                if not dry_run:
                    ensure_dir(destino_dir)
                    shutil.move(str(xml_path), str(destino))
                    cont["movidos"] += 1
                    if atualizar_banco:
                        cont["db_atualizados"] += atualizar_db(db_path, old_rel, new_rel, old_abs, new_abs)
            except Exception as exc:
                cont["erros"] += 1
                print(f"ERRO: {xml_path}: {exc}")

        if not dry_run:
            # Remove diretórios vazios, preservando se restou algum arquivo não XML.
            for d in sorted(todos_dir.rglob("*"), reverse=True):
                if d.is_dir():
                    try:
                        d.rmdir()
                    except OSError:
                        pass
            try:
                todos_dir.rmdir()
                cont["pastas_todos_periodos_removidas"] += 1
            except OSError:
                pass

    return cont


def main() -> None:
    parser = argparse.ArgumentParser(description="Reorganiza downloads/TODOS_PERIODOS em pastas MM-AAAA pela competência fiscal. Eventos usam AAMM da chave da NF-e.")
    parser.add_argument("--downloads", type=Path, default=ROOT / "downloads", help="Pasta downloads do sistema")
    parser.add_argument("--dry-run", action="store_true", help="Simula sem mover arquivos")
    parser.add_argument("--nao-atualizar-banco", action="store_true", help="Não atualiza caminhos na tabela documentos")
    args = parser.parse_args()

    print(APP)
    print(f"Raiz: {ROOT}")
    print(f"Downloads: {args.downloads}")
    print(f"Dry-run: {args.dry_run}")
    print()

    cont = reorganizar(args.downloads, dry_run=args.dry_run, atualizar_banco=not args.nao_atualizar_banco)
    print("\nResumo:")
    for k, v in sorted(cont.items()):
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
