from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

from loguru import logger


@dataclass(slots=True)
class FonteXmlItem:
    nome: str
    conteudo: bytes
    origem: str


class SaidasFonteExterna:
    """Leitor de XMLs vindos de fonte externa: ERP, emissor próprio, pasta local ou ZIP.

    Esse módulo NÃO consulta SEFAZ. Ele importa XML completo de saída que o cliente já possui
    em outro sistema, classifica por emit/dest no restante do pipeline e salva na estrutura
    contábil do período.
    """

    def __init__(self, fonte: str | Path) -> None:
        self.fonte = Path(fonte)
        if not self.fonte.exists():
            raise FileNotFoundError(f"Fonte de saídas não encontrada: {self.fonte}")

    def iter_xmls(self) -> Iterator[FonteXmlItem]:
        if self.fonte.is_dir():
            yield from self._iter_dir(self.fonte)
            return
        if self.fonte.is_file() and self.fonte.suffix.lower() == ".zip":
            yield from self._iter_zip(self.fonte)
            return
        if self.fonte.is_file() and self.fonte.suffix.lower() == ".xml":
            yield FonteXmlItem(nome=self.fonte.name, conteudo=self.fonte.read_bytes(), origem=str(self.fonte))
            return
        raise ValueError(f"Fonte de saídas inválida. Use pasta, .zip ou .xml: {self.fonte}")

    def _iter_dir(self, folder: Path) -> Iterator[FonteXmlItem]:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix.lower() == ".xml":
                try:
                    yield FonteXmlItem(nome=path.name, conteudo=path.read_bytes(), origem=str(path))
                except Exception as exc:
                    logger.warning("Falha lendo XML externo {}: {}", path, exc)
            elif path.is_file() and path.suffix.lower() == ".zip":
                yield from self._iter_zip(path)

    def _iter_zip(self, zip_path: Path) -> Iterator[FonteXmlItem]:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in sorted(zf.infolist(), key=lambda i: i.filename):
                if info.is_dir() or not info.filename.lower().endswith(".xml"):
                    continue
                try:
                    yield FonteXmlItem(nome=Path(info.filename).name, conteudo=zf.read(info), origem=f"{zip_path}!{info.filename}")
                except Exception as exc:
                    logger.warning("Falha lendo XML {} dentro de {}: {}", info.filename, zip_path, exc)
