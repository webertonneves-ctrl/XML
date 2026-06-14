from __future__ import annotations

import tempfile
import time
from pathlib import Path
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

import requests
import xmltodict
from lxml import etree
from loguru import logger

from core.utils import CircuitBreaker, retry_with_backoff, save_soap_error_dump

URL_PROD = "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
URL_HOMO = "https://hom.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
DISTRIBUICAO_DFE_VERSION = "V8.5-LOOP-NSU-137-PARCIAL"

UF_CODIGO_IBGE = {
    "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16", "TO": "17",
    "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25", "PE": "26", "AL": "27", "SE": "28", "BA": "29",
    "MG": "31", "ES": "32", "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43",
    "MS": "50", "MT": "51", "GO": "52", "DF": "53",
}


def normalizar_uf_codigo(uf: str | int | None) -> str:
    """Retorna o código IBGE da UF para a tag cUFAutor.

    O cUFAutor NÃO deve ser fixado em 91 no serviço NFeDistribuicaoDFe.
    Use a UF do interessado/estabelecimento consultado.
    """
    if uf is None:
        raise ValueError("UF vazia. Informe a coluna UF na planilha, ex.: GO, SP, MG.")
    value = str(uf).strip().upper()
    if not value:
        raise ValueError("UF vazia. Informe a coluna UF na planilha, ex.: GO, SP, MG.")
    if value in UF_CODIGO_IBGE:
        return UF_CODIGO_IBGE[value]
    if value.isdigit() and len(value) == 2 and value in set(UF_CODIGO_IBGE.values()):
        return value
    raise ValueError(f"UF/cUF inválida para cUFAutor: {uf!r}. Use sigla UF, ex.: GO, SP, MG, ou código IBGE de 2 dígitos.")


def _extrair_ret_dist_dfe(xml_response: bytes) -> dict[str, Any]:
    """Normaliza o retorno SOAP para o formato esperado pelo restante do sistema."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=True)
    root = etree.fromstring(xml_response, parser=parser)
    fault = root.xpath("//*[local-name()='Fault']")
    if fault:
        raise RuntimeError(etree.tostring(fault[0], encoding="unicode"))

    ret_nodes = root.xpath("//*[local-name()='retDistDFeInt']")
    if not ret_nodes:
        texto = xml_response.decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"Retorno SOAP sem retDistDFeInt. Inicio do retorno: {texto}")

    ret_xml = etree.tostring(ret_nodes[0], encoding="utf-8")
    ret = xmltodict.parse(ret_xml).get("retDistDFeInt", {})
    return {"nfeDistDFeInteresseResult": {"retDistDFeInt": ret}}


def extrair_diagnostico_retorno(retorno: dict[str, Any]) -> dict[str, Any]:
    ret = retorno.get("nfeDistDFeInteresseResult", {}).get("retDistDFeInt", {})
    lote = ret.get("loteDistDFeInt") or {}
    docs = lote.get("docZip", []) if isinstance(lote, dict) else []
    if isinstance(docs, dict):
        qtd_docs = 1
    elif isinstance(docs, list):
        qtd_docs = len(docs)
    else:
        qtd_docs = 0
    return {
        "cStat": str(ret.get("cStat", "")),
        "xMotivo": str(ret.get("xMotivo", "")),
        "ultNSU": str(ret.get("ultNSU", "0")).zfill(15),
        "maxNSU": str(ret.get("maxNSU", "0")).zfill(15),
        "qtdDocsRetornados": qtd_docs,
    }


def validar_cstat_distribuicao(diag: dict[str, Any]) -> None:
    cstat = diag.get("cStat", "")
    if cstat not in {"137", "138"}:
        raise RuntimeError(
            f"SEFAZ retornou cStat={cstat} - {diag.get('xMotivo', '')}. "
            f"ultNSU={diag.get('ultNSU')} maxNSU={diag.get('maxNSU')}"
        )


def salvar_retorno_sucesso(xml_response: bytes, cnpj: str, diag: dict[str, Any]) -> None:
    folder = Path("logs") / "retornos_sefaz"
    folder.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
    cstat = diag.get("cStat", "semcstat")
    filename = folder / f"distribuicao_{cnpj}_{timestamp}_cstat_{cstat}.xml"
    filename.write_bytes(xml_response)


class NFeDistribuicaoDFeClient:
    def __init__(
        self,
        cert_pem: bytes,
        key_pem: bytes,
        uf: str,
        homologacao: bool = False,
        timeout: int = 90,
    ) -> None:
        self.breaker = CircuitBreaker()
        self.timeout = timeout
        self.homologacao = homologacao
        self.tp_amb = "2" if homologacao else "1"
        self.url = URL_HOMO if homologacao else URL_PROD
        self.cuf_autor = normalizar_uf_codigo(uf)
        logger.info(
            "NFeDistribuicaoDFe {} endpoint={} cUFAutor={} uf={}",
            DISTRIBUICAO_DFE_VERSION, self.url, self.cuf_autor, uf,
        )

        self.cert_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pem")
        self.key_file = tempfile.NamedTemporaryFile(delete=False, suffix=".key")
        self.cert_file.write(cert_pem)
        self.key_file.write(key_pem)
        self.cert_file.flush()
        self.key_file.flush()
        self.cert = (self.cert_file.name, self.key_file.name)

    def _montar_dist_dfe(self, cnpj: str, ult_nsu: str | None = None, nsu: str | None = None, chave: str | None = None) -> str:
        cnpj = "".join(filter(str.isdigit, str(cnpj))).zfill(14)
        if chave:
            consulta = f"<consChNFe><chNFe>{escape(str(chave).strip())}</chNFe></consChNFe>"
        elif nsu:
            consulta = f"<consNSU><NSU>{str(nsu).zfill(15)}</NSU></consNSU>"
        else:
            consulta = f"<distNSU><ultNSU>{str(ult_nsu or '0').zfill(15)}</ultNSU></distNSU>"

        return (
            f'<distDFeInt versao="1.01" xmlns="http://www.portalfiscal.inf.br/nfe">'
            f"<tpAmb>{self.tp_amb}</tpAmb>"
            f"<cUFAutor>{self.cuf_autor}</cUFAutor>"
            f"<CNPJ>{cnpj}</CNPJ>"
            f"{consulta}"
            f"</distDFeInt>"
        )

    @staticmethod
    def _montar_envelope(dist_dfe_xml: str) -> str:
        # nfeDadosMsg aceita o XML distDFeInt como elemento filho; não deve ser texto escapado.
        return f"""<?xml version="1.0" encoding="utf-8"?>
<soap12:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
                 xmlns:xsd="http://www.w3.org/2001/XMLSchema"
                 xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">
  <soap12:Body>
    <nfeDistDFeInteresse xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe">
      <nfeDadosMsg>{dist_dfe_xml}</nfeDadosMsg>
    </nfeDistDFeInteresse>
  </soap12:Body>
</soap12:Envelope>"""

    def consultar_distribuicao(
        self,
        cnpj: str,
        ult_nsu: str | None = None,
        nsu: str | None = None,
        chave: str | None = None,
    ) -> dict[str, Any]:
        def _call() -> dict[str, Any]:
            self.breaker.before_call()
            start = time.perf_counter()
            dist_dfe = self._montar_dist_dfe(cnpj=cnpj, ult_nsu=ult_nsu, nsu=nsu, chave=chave)
            envelope = self._montar_envelope(dist_dfe)
            try:
                headers = {
                    "Content-Type": 'application/soap+xml; charset=utf-8; action="http://www.portalfiscal.inf.br/nfe/wsdl/NFeDistribuicaoDFe/nfeDistDFeInteresse"',
                    "Accept": "application/soap+xml, text/xml, */*",
                }
                response = requests.post(
                    self.url,
                    data=envelope.encode("utf-8"),
                    headers=headers,
                    cert=self.cert,
                    timeout=self.timeout,
                )
                if response.status_code == 404 and self.homologacao:
                    raise RuntimeError(
                        "Endpoint de homologacao da Distribuicao DFe retornou HTTP 404. "
                        "Para testar com XML real de cliente, rode em PRODUCAO: responda N em 'Rodar em homologacao?'. "
                        f"URL testada: {self.url}"
                    )
                response.raise_for_status()
                retorno = _extrair_ret_dist_dfe(response.content)
                diag = extrair_diagnostico_retorno(retorno)
                salvar_retorno_sucesso(response.content, cnpj, diag)
                # V6.3: não levantamos exceção para cStat 656/137/138 aqui.
                # O chamador decide se deve atualizar NSU, pausar ou encerrar a rotina.
                # Isso evita retry automático em consumo indevido, que agrava o bloqueio.
                elapsed = time.perf_counter() - start
                logger.info(
                    "Consulta distribuição CNPJ={} cUFAutor={} ult_nsu={} nsu={} chave={} ambiente={} cStat={} motivo={} ultNSU={} maxNSU={} docs={} tempo={:.2f}s",
                    cnpj, self.cuf_autor, ult_nsu, nsu, chave, self.tp_amb, diag.get("cStat"), diag.get("xMotivo"),
                    diag.get("ultNSU"), diag.get("maxNSU"), diag.get("qtdDocsRetornados"), elapsed,
                )
                retorno["__diagnostico"] = diag
                retorno["__request_xml"] = envelope
                self.breaker.success()
                return retorno
            except Exception as exc:
                self.breaker.failure()
                resposta = ""
                if "response" in locals():
                    resposta = response.text
                save_soap_error_dump(envelope, resposta or str(exc), Path("errors"), f"distribuicao_{cnpj}")
                raise

        return retry_with_backoff(_call)
