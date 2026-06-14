from __future__ import annotations

from typing import Any

from loguru import logger


class NFeConsultaEmitente:
    def consultar_protocolo(self, chave: str, uf: str) -> dict[str, Any]:
        logger.warning("Fallback de consulta protocolo não implementa WS estadual automaticamente. chave={} uf={}", chave, uf)
        return {"status": "nao_implementado", "chave": chave, "uf": uf}
