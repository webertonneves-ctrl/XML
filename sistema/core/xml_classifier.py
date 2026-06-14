from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from lxml import etree


def only_digits(value: object, width: int | None = None) -> str:
    digits = re.sub(r"\D", "", "" if value is None else str(value))
    if width:
        digits = digits.zfill(width)
    return digits


def normalizar_cnpj(value: object) -> str:
    digits = only_digits(value)
    if len(digits) == 15 and digits.endswith("0"):
        digits = digits[:-1]
    if len(digits) > 14:
        digits = digits[:14]
    return digits.zfill(14) if digits else ""


def local_name(node: etree._Element) -> str:
    try:
        return etree.QName(node).localname
    except Exception:
        return ""


def first_text(root: etree._Element, xpath: str) -> str:
    values = root.xpath(xpath)
    if not values:
        return ""
    value = values[0]
    if hasattr(value, "text"):
        return value.text or ""
    return str(value)


class XmlClassificacao(str, Enum):
    ENTRADA_COMPLETA = "entradas_xml_completo"
    SAIDA_COMPLETA = "saidas_xml_completo"
    ENTRADA_RESUMO_PENDENTE = "entradas_resumo_pendente"
    SAIDA_RESUMO = "saidas_resumo"
    EVENTO_ENTRADA = "eventos_entrada"
    EVENTO_SAIDA = "eventos_saida"
    EVENTO_OUTRO = "eventos_outros"
    OUTRO_XML = "outros_xml"
    DESCONHECIDO = "desconhecidos"


@dataclass(slots=True)
class XmlInfo:
    classificacao: XmlClassificacao
    tipo_xml: str
    chave: str
    chave_emit_cnpj: str
    emit_cnpj: str
    dest_cnpj: str
    data_documento: datetime | None
    modelo: str
    serie: str
    numero: str
    valor_total: str
    schema: str
    raiz: str
    evento_tipo: str
    evento_seq: str
    evento_cstat: str
    evento_xmotivo: str
    origem_justificativa: str

    @property
    def is_nfe_completa(self) -> bool:
        return self.classificacao in {XmlClassificacao.ENTRADA_COMPLETA, XmlClassificacao.SAIDA_COMPLETA}

    @property
    def is_resumo_nfe(self) -> bool:
        return self.classificacao in {XmlClassificacao.ENTRADA_RESUMO_PENDENTE, XmlClassificacao.SAIDA_RESUMO}

    @property
    def is_evento(self) -> bool:
        return self.classificacao in {XmlClassificacao.EVENTO_ENTRADA, XmlClassificacao.EVENTO_SAIDA, XmlClassificacao.EVENTO_OUTRO}


def parse_datetime(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        if len(value) == 10 and value[4] == "-":
            return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def extrair_data(root: etree._Element) -> datetime | None:
    for xp in (
        "//*[local-name()='dhEmi']/text()",
        "//*[local-name()='dEmi']/text()",
        "//*[local-name()='dhRecbto']/text()",
        "//*[local-name()='dhEvento']/text()",
        "//*[local-name()='dhRegEvento']/text()",
    ):
        dt = parse_datetime(first_text(root, xp))
        if dt:
            return dt
    return None


def extrair_chave(root: etree._Element, xml_bytes: bytes) -> str:
    candidates = [
        "//*[local-name()='chNFe']/text()",
        "//*[local-name()='chDFe']/text()",
        "//*[local-name()='infNFe']/@Id",
        "//*[local-name()='infEvento']/@chNFe",
        "//*[local-name()='retEvento']/*[local-name()='infEvento']/*[local-name()='chNFe']/text()",
    ]
    for xp in candidates:
        txt = first_text(root, xp).strip()
        if txt:
            digits = only_digits(txt.replace("NFe", "").replace("ID", ""))
            if len(digits) >= 44:
                return digits[:44]
    match = re.search(rb"\d{44}", xml_bytes)
    return match.group(0).decode("ascii") if match else ""


def cnpj_emitente_da_chave(chave: str) -> str:
    chave = only_digits(chave)
    if len(chave) != 44:
        return ""
    return chave[6:20]


def detectar_tipo_xml(schema: str, root: etree._Element) -> str:
    schema_l = (schema or "").lower()
    raiz = local_name(root).lower()
    if "procnfe" in schema_l or raiz == "nfeproc" or root.xpath("//*[local-name()='protNFe']"):
        return "procNFe"
    if "resnfe" in schema_l or raiz == "resnfe":
        return "resNFe"
    if "procevento" in schema_l or raiz == "proceventonfe":
        return "procEventoNFe"
    if "resevento" in schema_l or raiz == "resevento":
        return "resEvento"
    if raiz == "nfe" or root.xpath("/*[local-name()='NFe']") or root.xpath("//*[local-name()='infNFe']"):
        return "NFe"
    if root.xpath("//*[local-name()='evento']") or root.xpath("//*[local-name()='infEvento']"):
        return "evento"
    return raiz or "xml"


def extrair_emit_dest(root: etree._Element) -> tuple[str, str]:
    emit = first_text(root, "//*[local-name()='emit']/*[local-name()='CNPJ']/text()").strip()
    dest = first_text(root, "//*[local-name()='dest']/*[local-name()='CNPJ']/text()").strip()
    return normalizar_cnpj(emit) if emit else "", normalizar_cnpj(dest) if dest else ""


def extrair_dados_basicos(root: etree._Element) -> tuple[str, str, str, str]:
    modelo = first_text(root, "//*[local-name()='ide']/*[local-name()='mod']/text()").strip()
    serie = first_text(root, "//*[local-name()='ide']/*[local-name()='serie']/text()").strip()
    numero = first_text(root, "//*[local-name()='ide']/*[local-name()='nNF']/text()").strip()
    valor = first_text(root, "//*[local-name()='ICMSTot']/*[local-name()='vNF']/text()").strip()
    if not valor:
        valor = first_text(root, "//*[local-name()='resNFe']/*[local-name()='vNF']/text()").strip()
    return modelo, serie, numero, valor



def extrair_evento_status(root: etree._Element) -> tuple[str, str]:
    """Extrai status/motivo do processamento do evento.

    Para cancelamento de NF-e/NFC-e, o XML completo da nota permanece com
    protNFe/cStat=100. O cancelamento vem em XML separado de evento
    (procEventoNFe/resEvento), normalmente com tpEvento=110111 e cStat 135/155.
    """
    cstat = first_text(root, "//*[local-name()='retEvento']/*[local-name()='infEvento']/*[local-name()='cStat']/text()").strip()
    motivo = first_text(root, "//*[local-name()='retEvento']/*[local-name()='infEvento']/*[local-name()='xMotivo']/text()").strip()
    if not cstat:
        cstat = first_text(root, "//*[local-name()='resEvento']/*[local-name()='cStat']/text()").strip()
    if not motivo:
        motivo = first_text(root, "//*[local-name()='resEvento']/*[local-name()='xMotivo']/text()").strip()
    if not motivo:
        motivo = first_text(root, "//*[local-name()='detEvento']/*[local-name()='xJust']/text()").strip()
    return cstat, motivo

def extrair_evento(root: etree._Element) -> tuple[str, str]:
    tp = first_text(root, "//*[local-name()='infEvento']/*[local-name()='tpEvento']/text()").strip()
    seq = first_text(root, "//*[local-name()='infEvento']/*[local-name()='nSeqEvento']/text()").strip()
    if not tp:
        tp = first_text(root, "//*[local-name()='resEvento']/*[local-name()='tpEvento']/text()").strip()
    if not seq:
        seq = first_text(root, "//*[local-name()='resEvento']/*[local-name()='nSeqEvento']/text()").strip()
    return tp, seq


class XmlClassifier:
    @staticmethod
    def classificar(xml_bytes: bytes, cnpj_cliente: str, schema: str = "") -> XmlInfo:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)
        root = etree.fromstring(xml_bytes, parser=parser)
        cnpj_cliente = normalizar_cnpj(cnpj_cliente)
        chave = extrair_chave(root, xml_bytes)
        chave_emit = cnpj_emitente_da_chave(chave)
        emit, dest = extrair_emit_dest(root)
        tipo_xml = detectar_tipo_xml(schema, root)
        dt = extrair_data(root)
        modelo, serie, numero, valor = extrair_dados_basicos(root)
        evento_tipo, evento_seq = extrair_evento(root)
        evento_cstat, evento_xmotivo = extrair_evento_status(root)
        raiz = local_name(root)

        if tipo_xml in {"procNFe", "NFe"}:
            if emit == cnpj_cliente:
                classificacao = XmlClassificacao.SAIDA_COMPLETA
                motivo = "NF-e completa: emit/CNPJ é o CNPJ da empresa."
            elif dest == cnpj_cliente:
                classificacao = XmlClassificacao.ENTRADA_COMPLETA
                motivo = "NF-e completa: dest/CNPJ é o CNPJ da empresa."
            else:
                classificacao = XmlClassificacao.OUTRO_XML
                motivo = "NF-e completa sem emit/dest correspondente ao CNPJ da empresa."
        elif tipo_xml == "resNFe":
            if chave_emit == cnpj_cliente:
                classificacao = XmlClassificacao.SAIDA_RESUMO
                motivo = "Resumo NF-e: CNPJ emitente inferido pela chave é o CNPJ da empresa."
            else:
                classificacao = XmlClassificacao.ENTRADA_RESUMO_PENDENTE
                motivo = "Resumo NF-e: documento de terceiro recebido por distribuição; tratado como entrada pendente de XML completo."
        elif tipo_xml in {"procEventoNFe", "resEvento", "evento"}:
            if chave_emit == cnpj_cliente:
                classificacao = XmlClassificacao.EVENTO_SAIDA
                motivo = "Evento: CNPJ emitente inferido pela chave é o CNPJ da empresa."
            elif chave:
                classificacao = XmlClassificacao.EVENTO_ENTRADA
                motivo = "Evento: chave pertence a NF-e emitida por terceiro; tratado como evento de entrada."
            else:
                classificacao = XmlClassificacao.EVENTO_OUTRO
                motivo = "Evento sem chave de NF-e identificável."
        else:
            classificacao = XmlClassificacao.OUTRO_XML
            motivo = "XML sem tipo fiscal reconhecido pelo classificador."

        return XmlInfo(
            classificacao=classificacao,
            tipo_xml=tipo_xml,
            chave=chave or "sem_chave",
            chave_emit_cnpj=chave_emit,
            emit_cnpj=emit,
            dest_cnpj=dest,
            data_documento=dt,
            modelo=modelo,
            serie=serie,
            numero=numero,
            valor_total=valor,
            schema=schema or "",
            raiz=raiz,
            evento_tipo=evento_tipo,
            evento_seq=evento_seq,
            evento_cstat=evento_cstat,
            evento_xmotivo=evento_xmotivo,
            origem_justificativa=motivo,
        )
