"""Manifestação do Destinatário NF-e (V8.6).

Complete rewrite using requests (NOT zeep).
Sends events (tpEvento) to NFeRecepcaoEvento4 web service via SOAP 1.2.
"""
from __future__ import annotations

import tempfile
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import requests
import xmltodict
from loguru import logger

from core.utils import CircuitBreaker, retry_with_backoff, save_soap_error_dump
from core import xml_signer

URL_PROD = "https://www.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"
URL_HOMO = "https://hom.nfe.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx"

SOAP_ACTION = 'application/soap+xml; charset=utf-8; action="http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4/nfeRecepcaoEvento4"'

_DESC_EVENTO: dict[str, str] = {
    "210200": "Confirmacao da Operacao",
    "210210": "Ciencia da Operacao",
    "210220": "Desconhecimento da Operacao",
    "210240": "Operacao nao Realizada",
}


def _dh_evento_br() -> str:
    """Return current datetime in Brazil timezone (UTC-3) in ISO format for dhEvento."""
    now_utc = datetime.now(timezone.utc)
    br_offset = timedelta(hours=-3)
    now_br = now_utc.astimezone(timezone(br_offset))
    return now_br.strftime("%Y-%m-%dT%H:%M:%S-03:00")


def _build_env_evento(
    cnpj: str,
    chave: str,
    tipo_evento: str,
    sequencial: int,
    tp_amb: str,
    id_lote: str,
) -> str:
    """Build unsigned envEvento XML string."""
    desc_evento = _DESC_EVENTO.get(tipo_evento, "Ciencia da Operacao")
    n_seq = sequencial
    # cOrgao 91 = AN (Ambiente Nacional) for Manifestação do Destinatário
    return (
        f'<envEvento versao="1.00" xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'<idLote>{id_lote}</idLote>'
        f'<evento versao="1.00">'
        f'<infEvento Id="ID{tipo_evento}{chave}{n_seq:02d}">'
        f'<cOrgao>91</cOrgao>'
        f'<tpAmb>{tp_amb}</tpAmb>'
        f'<CNPJ>{cnpj}</CNPJ>'
        f'<chNFe>{chave}</chNFe>'
        f'<dhEvento>{_dh_evento_br()}</dhEvento>'
        f'<tpEvento>{tipo_evento}</tpEvento>'
        f'<nSeqEvento>{n_seq}</nSeqEvento>'
        f'<verEvento>1.00</verEvento>'
        f'<detEvento versao="1.00">'
        f'<descEvento>{desc_evento}</descEvento>'
        f'</detEvento>'
        f'</infEvento>'
        f'</evento>'
        f'</envEvento>'
    )


def _build_soap_envelope(signed_env_evento: str) -> str:
    """Wrap signed envEvento inside a SOAP 1.2 envelope."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soap12:Envelope'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        ' xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
        ' xmlns:soap12="http://www.w3.org/2003/05/soap-envelope">'
        '<soap12:Body>'
        '<nfeRecepcaoEvento4'
        ' xmlns="http://www.portalfiscal.inf.br/nfe/wsdl/NFeRecepcaoEvento4">'
        f'<nfeDadosMsg>{signed_env_evento}</nfeDadosMsg>'
        '</nfeRecepcaoEvento4>'
        '</soap12:Body>'
        '</soap12:Envelope>'
    )


def _parse_manifestacao_response(response_bytes: bytes) -> dict[str, Any]:
    """Parse SOAP response from NFeRecepcaoEvento4 and extract cStat, xMotivo, protocolo."""
    from lxml import etree as _etree
    parser = _etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=True)
    root = _etree.fromstring(response_bytes, parser=parser)

    # Check for SOAP Fault
    fault_nodes = root.xpath("//*[local-name()='Fault']")
    if fault_nodes:
        fault_text = _etree.tostring(fault_nodes[0], encoding="unicode")
        raise RuntimeError(f"SOAP Fault na resposta NFeRecepcaoEvento4: {fault_text}")

    # Try to find retEvento
    ret_nodes = root.xpath("//*[local-name()='retEnvEvento']")
    if not ret_nodes:
        # Try retEvento inside nfeRecepcaoEvento4Result
        ret_nodes = root.xpath("//*[local-name()='nfeRecepcaoEvento4Result']")

    if ret_nodes:
        ret_xml = _etree.tostring(ret_nodes[0], encoding="utf-8")
        parsed = xmltodict.parse(ret_xml)
        # Navigate the parsed dict
        inner = parsed
        for key in list(parsed.keys()):
            inner = parsed[key]
            break

        # retEnvEvento structure
        if isinstance(inner, dict):
            c_stat = str(inner.get("cStat", ""))
            x_motivo = str(inner.get("xMotivo", ""))
            # protocolo inside retEvento/infEvento
            protocolo = ""
            ret_evento = inner.get("retEvento") or inner.get("evento")
            if isinstance(ret_evento, dict):
                inf = ret_evento.get("infEvento", {})
                protocolo = str(inf.get("nProt", "") or "")
                if not c_stat:
                    c_stat = str(inf.get("cStat", ""))
                if not x_motivo:
                    x_motivo = str(inf.get("xMotivo", ""))
            elif isinstance(ret_evento, list) and ret_evento:
                inf = ret_evento[0].get("infEvento", {})
                protocolo = str(inf.get("nProt", "") or "")

            return {"cStat": c_stat, "xMotivo": x_motivo, "protocolo": protocolo}

    # Fallback: return raw text parsed
    text = response_bytes.decode("utf-8", errors="replace")[:500]
    return {"cStat": "", "xMotivo": f"Resposta não reconhecida: {text}", "protocolo": ""}


class ManifestacaoDestinatarioClient:
    """Client for NFeRecepcaoEvento4 web service (Manifestação do Destinatário).

    Uses requests with mTLS certificate authentication (no zeep dependency).
    """

    def __init__(
        self,
        cert_pem: bytes,
        key_pem: bytes,
        homologacao: bool = False,
        timeout: int = 90,
    ) -> None:
        self.breaker = CircuitBreaker()
        self.timeout = timeout
        self.homologacao = homologacao
        self.tp_amb = "2" if homologacao else "1"
        self.url = URL_HOMO if homologacao else URL_PROD
        self._cert_pem = cert_pem
        self._key_pem = key_pem
        self._temp_files: list[str] = []

        # Write cert/key to temp files for requests mTLS
        self._cert_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pem")
        self._cert_file.write(cert_pem)
        self._cert_file.flush()
        self._temp_files.append(self._cert_file.name)

        self._key_file = tempfile.NamedTemporaryFile(delete=False, suffix=".key")
        self._key_file.write(key_pem)
        self._key_file.flush()
        self._temp_files.append(self._key_file.name)

        self.session = requests.Session()
        self.session.cert = (self._cert_file.name, self._key_file.name)

        logger.info(
            "ManifestacaoDestinatarioClient V8.6 endpoint={} ambiente={}",
            self.url, "homologacao" if homologacao else "producao",
        )

    def fazer_manifestacao(
        self,
        cnpj: str,
        chave: str,
        tipo_evento: str,
        sequencial: int = 1,
    ) -> dict[str, Any]:
        """Send a Manifestação do Destinatário event to SEFAZ.

        Args:
            cnpj: CNPJ of the destinatário (14 digits, no punctuation).
            chave: NF-e access key (44 digits).
            tipo_evento: event type code (e.g. '210210' for Ciência da Operação).
            sequencial: event sequence number (default 1).

        Returns:
            dict with keys: cStat, xMotivo, protocolo.
        """
        def _call() -> dict[str, Any]:
            self.breaker.before_call()
            start = time.perf_counter()
            id_lote = str(int(time.time()))

            # 1. Build unsigned envEvento XML
            env_evento = _build_env_evento(
                cnpj=cnpj,
                chave=chave,
                tipo_evento=tipo_evento,
                sequencial=sequencial,
                tp_amb=self.tp_amb,
                id_lote=id_lote,
            )

            # 2. Sign it using xml_signer
            try:
                signed_env_evento = xml_signer.sign_nfe_evento(
                    env_evento_xml=env_evento,
                    cert_pem=self._cert_pem,
                    private_key_pem=self._key_pem,
                )
            except Exception as exc:
                raise RuntimeError(f"Falha ao assinar envEvento: {exc}") from exc

            # 3. Build SOAP envelope
            soap_envelope = _build_soap_envelope(signed_env_evento)

            # 4. POST to SEFAZ
            try:
                headers = {
                    "Content-Type": SOAP_ACTION,
                    "Accept": "application/soap+xml, text/xml, */*",
                }
                response = self.session.post(
                    self.url,
                    data=soap_envelope.encode("utf-8"),
                    headers=headers,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                elapsed = time.perf_counter() - start

                # 5. Parse response
                result = _parse_manifestacao_response(response.content)

                logger.info(
                    "Manifestação CNPJ={} chave={} evento={} cStat={} motivo={} protocolo={} tempo={:.2f}s",
                    cnpj, chave, tipo_evento,
                    result.get("cStat"), result.get("xMotivo"), result.get("protocolo"),
                    elapsed,
                )
                self.breaker.success()
                return result

            except Exception as exc:
                self.breaker.failure()
                resp_text = ""
                if "response" in dir():
                    try:
                        resp_text = response.text
                    except Exception:
                        pass
                save_soap_error_dump(soap_envelope, resp_text or str(exc), Path("errors"), f"manifestacao_{cnpj}")
                raise

        return retry_with_backoff(_call)

    def cleanup(self) -> None:
        """Remove temporary cert/key files."""
        import os
        for path in self._temp_files:
            try:
                os.unlink(path)
            except OSError:
                pass
        self._temp_files.clear()
