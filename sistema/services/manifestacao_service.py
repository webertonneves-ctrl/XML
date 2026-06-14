"""Manifestação do Destinatário Service (V8.6).

Orchestrates sending Ciência/Confirmação/Desconhecimento events and
re-consulting the full procNFe XML via NFeDistribuicaoDFe consChNFe.
"""
from __future__ import annotations

import gzip
import base64
import time
from pathlib import Path
from typing import Any, Callable

from loguru import logger

from core.certificate_handler import CertificateHandler
from core.manifestacao_destinatario import ManifestacaoDestinatarioClient
from core.nfe_distribuicao_dfe import NFeDistribuicaoDFeClient
from core.utils import ensure_dir, sanitize_filename
from core.xml_classifier import XmlClassifier, XmlClassificacao, normalizar_cnpj
from database.db_handler import DBHandler


def _decode_doczip(text: str) -> bytes:
    """Decode base64+gzip docZip content."""
    return gzip.decompress(base64.b64decode(text))


def _dt_iso(dt) -> str:
    return dt.isoformat() if dt else ""


class ManifestacaoService:
    """Service for sending Manifestação do Destinatário events and re-consulting XMLs."""

    def __init__(
        self,
        download_dir: Path,
        db_path: Path,
        homologacao: bool = False,
    ) -> None:
        self.download_dir = Path(download_dir)
        self.db = DBHandler(db_path)
        self.homologacao = homologacao

    def processar_pendencias_empresa(
        self,
        cliente: dict,
        tipo_evento: str = "210210",
        max_items: int = 50,
        log_callback: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Send manifestation events for pending resNFe items, then re-consult by key.

        Args:
            cliente: dict with cnpj, razao_social, caminho_certificado_pfx,
                     senha_certificado, uf.
            tipo_evento: event type (default '210210' = Ciência da Operação).
            max_items: maximum number of pending items to process.
            log_callback: optional callable to receive log messages.

        Returns:
            Summary dict with: manifestadas, resolvidas, erros, rejeitadas.
        """
        def _log(msg: str) -> None:
            logger.info(msg)
            if log_callback:
                try:
                    log_callback(msg)
                except Exception:
                    pass

        cnpj = normalizar_cnpj(cliente.get("cnpj", ""))
        razao = cliente.get("razao_social", cnpj)
        resultado = {"manifestadas": 0, "resolvidas": 0, "erros": 0, "rejeitadas": 0}

        pendencias = self.db.listar_pendencias_manifestacao(
            cnpj=cnpj,
            status="pendente",
            limit=max_items,
        )

        if not pendencias:
            _log(f"[Manifestação] {razao} ({cnpj}): nenhuma pendência.")
            return resultado

        _log(f"[Manifestação] {razao} ({cnpj}): {len(pendencias)} pendência(s) encontrada(s).")

        # Load certificate
        try:
            cert_data = CertificateHandler.load_pfx(
                cliente["caminho_certificado_pfx"],
                cliente.get("senha_certificado", ""),
            )
        except Exception as exc:
            _log(f"[Manifestação] ERRO ao carregar certificado {razao}: {exc}")
            resultado["erros"] += len(pendencias)
            return resultado

        client = ManifestacaoDestinatarioClient(
            cert_pem=cert_data.cert_pem,
            key_pem=cert_data.private_key_pem,
            homologacao=self.homologacao,
        )

        try:
            for pend in pendencias:
                chave = pend.get("chave_nfe", "")
                if not chave:
                    resultado["erros"] += 1
                    continue

                # Check for duplicate event
                if self.db.manifestacao_exists(cnpj, chave, tipo_evento):
                    _log(f"[Manifestação] Evento {tipo_evento} já registrado para chave={chave}. Pulando.")
                    # Still attempt reconsult
                    reconsult = self.reconsultar_por_chave(cliente, chave, self.download_dir)
                    if reconsult:
                        resultado["resolvidas"] += 1
                        self.db.atualizar_pendencia_status(
                            cnpj, chave, "resolvida",
                            motivo="XML completo obtido via reconsulta.",
                            protocolo=reconsult.get("protocolo"),
                        )
                    continue

                try:
                    resp = client.fazer_manifestacao(cnpj, chave, tipo_evento)
                    c_stat = str(resp.get("cStat", ""))
                    x_motivo = str(resp.get("xMotivo", ""))
                    protocolo = str(resp.get("protocolo", "") or "")

                    # cStat 135 = evento registrado; 573 = duplicado (já existe)
                    if c_stat in {"135", "136", "573"}:
                        resultado["manifestadas"] += 1
                        _log(f"[Manifestação] OK chave={chave} cStat={c_stat} motivo={x_motivo}")
                        self.db.insert_manifestacao(cnpj, chave, tipo_evento, protocolo or None, "registrado")
                        self.db.atualizar_pendencia_status(
                            cnpj, chave, "manifestado",
                            motivo=f"cStat={c_stat} {x_motivo}",
                            protocolo=protocolo or None,
                        )
                        # Try immediate reconsult
                        time.sleep(3)
                        reconsult = self.reconsultar_por_chave(cliente, chave, self.download_dir)
                        if reconsult:
                            resultado["resolvidas"] += 1
                            self.db.atualizar_pendencia_status(
                                cnpj, chave, "resolvida",
                                motivo="XML completo obtido via reconsulta após manifestação.",
                                protocolo=reconsult.get("protocolo") or protocolo or None,
                            )
                    else:
                        resultado["rejeitadas"] += 1
                        _log(f"[Manifestação] REJEITADO chave={chave} cStat={c_stat} motivo={x_motivo}")
                        self.db.atualizar_pendencia_status(
                            cnpj, chave, "erro_manifestacao",
                            motivo=f"cStat={c_stat} {x_motivo}",
                        )

                except Exception as exc:
                    resultado["erros"] += 1
                    _log(f"[Manifestação] ERRO ao manifestar chave={chave}: {exc}")
                    self.db.atualizar_pendencia_status(
                        cnpj, chave, "erro_manifestacao",
                        motivo=str(exc)[:500],
                    )

        finally:
            client.cleanup()

        _log(
            f"[Manifestação] {razao}: manifestadas={resultado['manifestadas']} "
            f"resolvidas={resultado['resolvidas']} erros={resultado['erros']} "
            f"rejeitadas={resultado['rejeitadas']}"
        )
        return resultado

    def reconsultar_por_chave(
        self,
        cliente: dict,
        chave: str,
        download_dir: Path,
        periodo=None,
    ) -> dict | None:
        """Use NFeDistribuicaoDFe consChNFe to fetch the full procNFe for a key.

        If procNFe is received, saves to compras_modelo_55/65 and returns info dict.
        Returns None if not available yet.

        Args:
            cliente: dict with cnpj, caminho_certificado_pfx, senha_certificado, uf.
            chave: NF-e access key (44 digits).
            download_dir: root download directory.
            periodo: optional Periodo for date filtering (None = accept all).

        Returns:
            dict with classification info if procNFe was saved, None otherwise.
        """
        cnpj = normalizar_cnpj(cliente.get("cnpj", ""))
        try:
            cert_data = CertificateHandler.load_pfx(
                cliente["caminho_certificado_pfx"],
                cliente.get("senha_certificado", ""),
            )
        except Exception as exc:
            logger.error("reconsultar_por_chave: erro certificado cnpj={} chave={}: {}", cnpj, chave, exc)
            return None

        try:
            dist = NFeDistribuicaoDFeClient(
                cert_pem=cert_data.cert_pem,
                key_pem=cert_data.private_key_pem,
                uf=cliente.get("uf", "SP"),
                homologacao=self.homologacao,
            )
            retorno = dist.consultar_distribuicao(cnpj, chave=chave)
        except Exception as exc:
            logger.error("reconsultar_por_chave: erro consulta cnpj={} chave={}: {}", cnpj, chave, exc)
            return None

        # Extract docZip items
        lote = (
            retorno
            .get("nfeDistDFeInteresseResult", {})
            .get("retDistDFeInt", {})
            .get("loteDistDFeInt") or {}
        )
        docs = lote.get("docZip", []) if isinstance(lote, dict) else []
        if isinstance(docs, dict):
            docs = [docs]

        for doc in docs:
            schema = doc.get("@schema", "")
            text = doc.get("#text", "")
            if not text:
                continue
            try:
                xml_bytes = _decode_doczip(text)
                info = XmlClassifier.classificar(xml_bytes, cnpj, schema=schema)
                if info.classificacao not in (
                    XmlClassificacao.ENTRADA_COMPLETA,
                    XmlClassificacao.SAIDA_COMPLETA,
                ):
                    continue
                modelo = str(info.modelo or "").strip()
                if modelo not in {"55", "65"}:
                    continue
                if self.db.documento_salvo_existe(cnpj, info.chave or chave, info.classificacao.value):
                    logger.info("reconsultar_por_chave: XML já salvo cnpj={} chave={}", cnpj, chave)
                    return {"chave": chave, "classificacao": info.classificacao.value, "protocolo": None}

                # Build destination path
                razao = sanitize_filename(str(cliente.get("razao_social", cnpj))[:80])
                dt = info.data_documento
                if dt:
                    mes_label = f"{dt.month:02d}-{dt.year}"
                else:
                    mes_label = "SEM_DATA"

                if info.classificacao == XmlClassificacao.ENTRADA_COMPLETA:
                    subdir = f"compras_modelo_{modelo}"
                else:
                    subdir = f"vendas_modelo_{modelo}"

                base = Path(download_dir) / f"{razao}_{cnpj}" / mes_label / subdir
                ensure_dir(base)
                dt_part = dt.date().isoformat() if dt else "sem_data"
                filename = f"{dt_part}_{chave}_{info.tipo_xml}_RECONSULTA.xml"
                path = base / filename
                if path.exists():
                    path = base / f"{path.stem}_{int(time.time())}{path.suffix}"
                path.write_bytes(xml_bytes)

                self.db.inserir_documento({
                    "cnpj_cliente": cnpj,
                    "chave": info.chave or chave,
                    "nsu": "",
                    "schema": info.schema,
                    "tipo_xml": info.tipo_xml,
                    "classificacao": info.classificacao.value,
                    "origem": "reconsulta_manifestacao",
                    "data_documento": _dt_iso(info.data_documento),
                    "emit_cnpj": info.emit_cnpj,
                    "dest_cnpj": info.dest_cnpj,
                    "chave_emit_cnpj": info.chave_emit_cnpj,
                    "modelo": info.modelo,
                    "serie": info.serie,
                    "numero": info.numero,
                    "valor_total": info.valor_total,
                    "evento_tipo": info.evento_tipo,
                    "evento_seq": info.evento_seq,
                    "caminho_arquivo": str(path),
                    "status": "salvo",
                })

                logger.info(
                    "reconsultar_por_chave: XML salvo cnpj={} chave={} path={}",
                    cnpj, chave, path,
                )
                return {
                    "chave": chave,
                    "classificacao": info.classificacao.value,
                    "caminho": str(path),
                    "protocolo": None,
                }

            except Exception as exc:
                logger.error("reconsultar_por_chave: erro ao processar docZip chave={}: {}", chave, exc)

        return None
