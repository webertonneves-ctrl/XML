from __future__ import annotations
import shutil
from datetime import datetime
from pathlib import Path

PASTAS_TECNICAS = {
    "entradas_resumo_pendente",
    "saidas_resumo",
    "eventos_entrada",
    "eventos_saida",
    "eventos_outros",
    "outros_xml",
    "desconhecidos",
}

def main() -> None:
    base = Path(__file__).resolve().parents[1]
    downloads = base / "downloads"
    if not downloads.exists():
        print(f"Pasta downloads não encontrada: {downloads}")
        return

    destino_raiz = downloads / "_IGNORADOS_RESUMOS_EVENTOS_BACKUP" / datetime.now().strftime("%Y%m%d_%H%M%S")
    movidos = 0

    for pasta in list(downloads.rglob("*")):
        if not pasta.is_dir():
            continue
        if pasta.name not in PASTAS_TECNICAS:
            continue
        arquivos = [p for p in pasta.rglob("*") if p.is_file()]
        if not arquivos:
            continue

        rel = pasta.relative_to(downloads)
        destino = destino_raiz / rel
        destino.mkdir(parents=True, exist_ok=True)

        for arq in arquivos:
            alvo = destino / arq.name
            if alvo.exists():
                alvo = destino / f"{arq.stem}_{int(datetime.now().timestamp())}{arq.suffix}"
            shutil.move(str(arq), str(alvo))
            movidos += 1

    print(f"Arquivos técnicos movidos: {movidos}")
    if movidos:
        print(f"Backup criado em: {destino_raiz}")
    print("Concluído. Nenhum XML completo de compra/venda foi apagado.")

if __name__ == "__main__":
    main()
