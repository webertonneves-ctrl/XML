from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.xml_classifier import XmlClassifier, normalizar_cnpj  # noqa: E402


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
        return datetime(ano, mes, 1)
    except Exception:
        return None


def ref_contabil(info):
    if getattr(info, "is_evento", False):
        dt = data_competencia_chave_nfe(getattr(info, "chave", ""))
        if dt:
            return dt
    return info.data_documento


def auditar(pasta: Path, cnpj: str, saida: Path):
    cnpj = normalizar_cnpj(cnpj)
    rows = []
    cont = Counter()
    for xml_path in sorted(pasta.rglob("*.xml")):
        try:
            data = xml_path.read_bytes()
            info = XmlClassifier.classificar(data, cnpj, schema="auditoria")
            dt_ref = ref_contabil(info)
            chave_aamm = ""
            if info.chave and len(info.chave) >= 6:
                chave_aamm = info.chave[2:6]
            row = {
                "arquivo": str(xml_path),
                "nome_arquivo": xml_path.name,
                "tipo_xml": info.tipo_xml,
                "classificacao": info.classificacao.value,
                "chave": info.chave,
                "aamm_chave": chave_aamm,
                "cnpj_emitente_chave": info.chave_emit_cnpj,
                "emit_cnpj_xml": info.emit_cnpj,
                "dest_cnpj_xml": info.dest_cnpj,
                "data_xml": info.data_documento.isoformat() if info.data_documento else "",
                "competencia_contabil": dt_ref.strftime("%m-%Y") if dt_ref else "SEM_DATA",
                "evento_tipo": info.evento_tipo,
                "evento_seq": info.evento_seq,
                "numero": info.numero,
                "serie": info.serie,
                "valor_total": info.valor_total,
                "observacao": info.origem_justificativa,
            }
            rows.append(row)
            cont[info.classificacao.value] += 1
            cont[f"competencia_{row['competencia_contabil']}"] += 1
        except Exception as exc:
            rows.append({"arquivo": str(xml_path), "erro": str(exc)})
            cont["erros"] += 1

    df = pd.DataFrame(rows)
    saida.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(saida, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="auditoria")
        resumo = pd.DataFrame([{"indicador": k, "quantidade": v} for k, v in sorted(cont.items())])
        resumo.to_excel(writer, index=False, sheet_name="resumo")
    print(f"Auditoria gerada: {saida}")
    print("Resumo:")
    for k, v in sorted(cont.items()):
        print(f"  {k}: {v}")


def main():
    parser = argparse.ArgumentParser(description="Audita XMLs de uma pasta e mostra classificação real, eventos e competência fiscal.")
    parser.add_argument("--pasta", type=Path, required=True, help="Pasta contendo XMLs")
    parser.add_argument("--cnpj", required=True, help="CNPJ da empresa auditada")
    parser.add_argument("--saida", type=Path, default=ROOT / "reports" / "auditoria_xml_pasta.xlsx", help="Arquivo XLSX de saída")
    args = parser.parse_args()
    auditar(args.pasta, args.cnpj, args.saida)


if __name__ == "__main__":
    main()
