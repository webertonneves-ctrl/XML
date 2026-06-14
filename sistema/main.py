from __future__ import annotations

import argparse
import calendar
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from loguru import logger
from tqdm import tqdm

from core.certificate_handler import CertificateHandler
from core.nfe_distribuicao_dfe import NFeDistribuicaoDFeClient, extrair_diagnostico_retorno
from core.saida_importer import SaidasFonteExterna
from core.utils import compact_old_xmls, decode_doczip_base64, ensure_dir, sanitize_filename
from core.xml_classifier import XmlClassificacao, XmlClassifier, extrair_emit_dest, normalizar_cnpj, parse_datetime, cnpj_emitente_da_chave
from database.db_handler import DBHandler
from models.cliente import Cliente

APP_VERSION = "V8.6 MANIFESTACAO DESTINATARIO 210210 - 2026-06-14"
MODELOS_NOTA_PERMITIDOS = {"55", "65"}
DATA_INICIO_HISTORICO_PADRAO = date(2026, 1, 1)


@dataclass(frozen=True)
class Periodo:
    inicial: date
    final: date

    @property
    def label(self) -> str:
        if self.inicial.year == self.final.year and self.inicial.month == self.final.month:
            return f"{self.inicial.month:02d}-{self.inicial.year}"
        return f"{self.inicial.isoformat()}_a_{self.final.isoformat()}"


def periodo_mes_anterior(hoje: date | None = None) -> Periodo:
    hoje = hoje or date.today()
    ano = hoje.year
    mes = hoje.month - 1
    if mes == 0:
        mes = 12
        ano -= 1
    ultimo_dia = calendar.monthrange(ano, mes)[1]
    return Periodo(date(ano, mes, 1), date(ano, mes, ultimo_dia))


def parse_data_br_ou_iso(value: str | None) -> date | None:
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Data inválida: {value!r}. Use DD/MM/AAAA ou AAAA-MM-DD.")


def montar_periodo(data_inicial: str | None, data_final: str | None, todos_periodos: bool = False) -> Periodo | None:
    if todos_periodos:
        return None
    ini = parse_data_br_ou_iso(data_inicial)
    fim = parse_data_br_ou_iso(data_final)
    if ini and fim:
        if fim < ini:
            raise ValueError("Data final menor que data inicial.")
        return Periodo(ini, fim)
    if ini and not fim:
        return Periodo(ini, ini)
    if fim and not ini:
        return Periodo(fim, fim)
    return periodo_mes_anterior()


def dentro_periodo(dt: datetime | None, periodo: Periodo | None) -> bool:
    if periodo is None:
        return True
    if dt is None:
        return False
    return periodo.inicial <= dt.date() <= periodo.final


def _dt_iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def data_competencia_chave_nfe(chave: str) -> datetime | None:
    """Extrai a competência fiscal da NF-e pela chave de acesso.

    Chave NF-e modelo 55: cUF(2) + AAMM(4) + CNPJ emitente(14) + ...
    Exemplo: 522604... => 04/2026.
    Usado especialmente para eventos, porque o XML do evento possui data do evento
    e não necessariamente a competência da nota fiscal original.
    """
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


def data_referencia_contabil_info(info) -> datetime | None:
    """Data usada para filtro e pasta contábil.

    Regra V7.2:
    - procNFe/NFe/resNFe: usa dhEmi/dEmi/dhRecbto extraído do próprio XML.
    - procEventoNFe/resEvento/evento: usa a competência AAMM da chave da NF-e.

    Motivo: evento pode ocorrer em abril/2026 sobre uma nota de maio/2025.
    Se usarmos dhEvento, o evento cai indevidamente em 04-2026. Para fechamento
    mensal contábil por emissão da nota, a referência correta do evento é a
    competência da NF-e original.
    """
    try:
        if getattr(info, "is_evento", False):
            dt_chave = data_competencia_chave_nfe(getattr(info, "chave", ""))
            if dt_chave:
                return dt_chave
    except Exception:
        pass
    return getattr(info, "data_documento", None)


def dentro_periodo_info(info, periodo: Periodo | None) -> bool:
    return dentro_periodo(data_referencia_contabil_info(info), periodo)


def label_mes_documento(dt: datetime | None, periodo: Periodo | None = None) -> str:
    """Mantido por compatibilidade: define pasta MM-AAAA pela data recebida."""
    if dt is not None:
        return f"{dt.month:02d}-{dt.year}"
    if periodo is not None and periodo.inicial.year == periodo.final.year and periodo.inicial.month == periodo.final.month:
        return periodo.label
    return "SEM_DATA"


def label_mes_info(info, periodo: Periodo | None = None) -> str:
    """Define a pasta contábil do XML pela regra V7.2.

    Eventos são salvos pela competência da chave da NF-e, não pela data do evento.
    XMLs completos/resumos continuam pela data de emissão/recebimento do documento.
    """
    return label_mes_documento(data_referencia_contabil_info(info), periodo)


def resolver_caminho_excel(excel_path: Path) -> Path:
    """Resolve caminho de planilha de clientes com fallback seguro.

    Evita o erro comum de apontar para a pasta antiga do projeto.
    Ordem de busca:
    1. Caminho informado exatamente pelo usuário;
    2. Arquivo com o mesmo nome na pasta atual;
    3. Arquivo com o mesmo nome na pasta do sistema;
    4. clientes_modelo.xlsx na pasta do sistema, quando o nome informado foi clientes_modelo.xlsx.
    """
    base_dir = Path(__file__).resolve().parent
    candidatos: list[Path] = []

    informado = Path(excel_path).expanduser()
    candidatos.append(informado)

    if not informado.is_absolute():
        candidatos.append(Path.cwd() / informado)
        candidatos.append(base_dir / informado)
    else:
        candidatos.append(Path.cwd() / informado.name)
        candidatos.append(base_dir / informado.name)

    if informado.name.lower() == "clientes_modelo.xlsx":
        candidatos.append(base_dir / "clientes_modelo.xlsx")

    vistos: set[str] = set()
    for candidato in candidatos:
        candidato = candidato.resolve() if candidato.exists() else candidato
        chave = str(candidato).lower()
        if chave in vistos:
            continue
        vistos.add(chave)
        if candidato.exists() and candidato.is_file():
            if candidato != informado:
                print(f"AVISO: planilha informada não encontrada no caminho original: {informado}")
                print(f"AVISO: usando planilha encontrada em: {candidato}")
            return candidato

    mensagem = [
        "Planilha Excel não encontrada.",
        f"Caminho informado: {informado}",
        "",
        "Correção rápida:",
        f"1. Use a planilha desta pasta: {base_dir / 'clientes_modelo.xlsx'}",
        "2. Ou deixe o campo da planilha vazio se as empresas já foram cadastradas no banco desta versão.",
        "3. Ou copie sua planilha real para a pasta do sistema V6.3 e informe somente o nome do arquivo.",
    ]
    raise FileNotFoundError("\n".join(mensagem))


class NFeDownloader:
    def __init__(
        self,
        db_path: Path = Path("database/nfe_downloader.db"),
        homologacao: bool = False,
        download_dir: Path = Path("downloads"),
        reports_dir: Path = Path("reports"),
        logs_dir: Path = Path("logs"),
        errors_dir: Path = Path("errors"),
        periodo: Periodo | None = None,
        max_workers: int = 3,
        max_consultas_por_empresa: int = 200,
        pausa_entre_consultas: float = 1.0,
        carga_inicial_auto: bool = True,
        forcar_carga_inicial: bool = False,
        data_inicio_historico: date | None = None,
        respeitar_bloqueio_sefaz: bool = True,
    ) -> None:
        self.download_dir = Path(download_dir)
        self.reports_dir = Path(reports_dir)
        self.logs_dir = Path(logs_dir)
        self.errors_dir = Path(errors_dir)
        for folder in (Path("database"), self.logs_dir, self.download_dir, self.reports_dir, self.errors_dir):
            ensure_dir(folder)
        logger.remove()
        logger.add(lambda msg: print(msg, end=""), level="INFO")
        logger.add(str(self.logs_dir / "nfe_downloader.log"), rotation="20 MB", retention="30 days", level="INFO")
        self.db = DBHandler(db_path)
        self.homologacao = homologacao
        self.periodo = periodo
        self.max_workers = max_workers
        self.max_consultas_por_empresa = max_consultas_por_empresa
        self.pausa_entre_consultas = pausa_entre_consultas
        self.carga_inicial_auto = carga_inicial_auto
        self.forcar_carga_inicial = forcar_carga_inicial
        self.data_inicio_historico = data_inicio_historico or DATA_INICIO_HISTORICO_PADRAO
        self.respeitar_bloqueio_sefaz = respeitar_bloqueio_sefaz

    def cadastrar_empresas_excel(self, excel_path: Path) -> None:
        excel_path = resolver_caminho_excel(excel_path)
        print(f"Planilha de clientes: {excel_path}")

        df = pd.read_excel(excel_path)
        obrigatorias = {"Razao_Social", "CNPJ", "Caminho_Certificado_PFX", "Senha_Certificado", "UF"}
        faltantes = obrigatorias - set(df.columns)
        if faltantes:
            raise ValueError(f"Planilha sem colunas obrigatórias: {sorted(faltantes)}")

        cadastradas = 0
        ignoradas = 0
        for idx, row in df.iterrows():
            cliente = Cliente(
                razao_social=str(row["Razao_Social"]).strip(),
                cnpj=normalizar_cnpj(row["CNPJ"]),
                caminho_certificado_pfx=str(row["Caminho_Certificado_PFX"]).strip(),
                senha_certificado=str(row["Senha_Certificado"]).strip(),
                uf=str(row["UF"]).strip().upper(),
                data_inicio_historico=str(row.get("Data_Inicio_Historico", "2026-01-01")).strip() or "2026-01-01",
            )
            if cliente.cnpj and cliente.cnpj != "00000000000000":
                self.db.upsert_cliente(cliente)
                cadastradas += 1
            else:
                ignoradas += 1

        print(f"Clientes cadastrados/atualizados: {cadastradas}")
        if ignoradas:
            print(f"Linhas ignoradas por CNPJ inválido/vazio: {ignoradas}")

    def _base_resultado(self, cliente: dict) -> dict[str, Any]:
        periodo_ini = self.periodo.inicial.isoformat() if self.periodo else "TODOS"
        periodo_fim = self.periodo.final.isoformat() if self.periodo else "TODOS"
        return {
            "CNPJ": cliente.get("cnpj", ""),
            "Razao Social": cliente.get("razao_social", ""),
            "UF": cliente.get("uf", ""),
            "Periodo Inicial": periodo_ini,
            "Periodo Final": periodo_fim,
            "NSU Inicial": self.db.get_ult_nsu(cliente.get("cnpj", ""), "distribuicao"),
            "NSU Final": self.db.get_ult_nsu(cliente.get("cnpj", ""), "distribuicao"),
            "maxNSU": "",
            "Ultimo cStat": "",
            "Ultimo Motivo": "",
            "Consultas Realizadas": 0,
            "Lotes 137 Vazios": 0,
            "Continua Apos 137 Parcial": 0,
            "Docs Recebidos SEFAZ": 0,
            "Docs Fora do Periodo": 0,
            "Docs Com Erro": 0,
            "Carga Inicial Status": cliente.get("carga_inicial_status", ""),
            "Data Inicio Historico": cliente.get("data_inicio_historico", ""),
            "Carga Inicial Aplicada": "nao",

            # V8: objetivo contábil real = somente XML completo de autorização,
            # modelo 55 (NF-e) e modelo 65 (NFC-e). Nada de resumo ou evento em downloads.
            "Compras Modelo 55": 0,
            "Compras Modelo 65": 0,
            "Vendas Modelo 55": 0,
            "Vendas Modelo 65": 0,
            "XML Completo Entrada": 0,
            "XML Completo Saida DFe": 0,
            "XML Completo Saida Fonte Externa": 0,

            # Contadores de auditoria: não são salvos em downloads.
            "Resumos Ignorados": 0,
            "Pendencias Manifestacao Registradas": 0,
            "Pendencias Manifestacao Duplicadas": 0,
            "Eventos Ignorados": 0,
            "Cancelamentos Detectados": 0,
            "Notas Canceladas Ignoradas": 0,
            "Notas Canceladas Movidas": 0,
            "XMLs Ignorados Modelo Diferente": 0,
            "Outros XML Ignorados": 0,
            "Duplicados Ignorados": 0,
            "Arquivos Externos Lidos": 0,
            "Arquivos Externos Ignorados": 0,
            "Vendas Externas Ignoradas Nao Emitidas Pela Empresa": 0,
            "Pendencias Manifestacao": self.db.count_pendencias_manifestacao(cliente.get("cnpj")),
            "Ambiente": "homologacao" if self.homologacao else "producao",
            "Bloqueio SEFAZ Ativo": "nao",
            "Bloqueado Ate": "",
            "Bloqueio Motivo": "",
            "Status": "sucesso",
            "Avisos": "",
            "Erros": "",
        }

    def _cliente_deve_carga_inicial(self, cliente: dict) -> bool:
        if self.forcar_carga_inicial:
            return True
        if not self.carga_inicial_auto:
            return False
        return str(cliente.get("carga_inicial_status") or "").lower() in {"pendente", "erro", "bloqueado_consumo_indevido"}

    def _periodo_efetivo_cliente(self, cliente: dict) -> Periodo | None:
        """Define período real da execução para a empresa.

        Regra V8.1: empresas novas/pedidas em carga inicial usam 01/01/2026 até hoje,
        mesmo que a configuração global esteja como mês anterior ou todos os períodos.
        """
        if self._cliente_deve_carga_inicial(cliente):
            raw = str(cliente.get("data_inicio_historico") or "").strip() or self.data_inicio_historico.isoformat()
            try:
                ini = parse_data_br_ou_iso(raw) or self.data_inicio_historico
            except Exception:
                ini = self.data_inicio_historico
            hoje = date.today()
            if ini > hoje:
                ini = DATA_INICIO_HISTORICO_PADRAO
            return Periodo(ini, hoje)
        return self.periodo

    def _marcar_carga_inicial_inicio(self, cliente: dict) -> None:
        if self._cliente_deve_carga_inicial(cliente):
            self.db.set_carga_inicial_status(cliente["cnpj"], "em_andamento", inicio=datetime.utcnow().isoformat())

    def _marcar_carga_inicial_fim(self, cliente: dict, resultado: dict[str, Any]) -> None:
        if not self._cliente_deve_carga_inicial(cliente) and resultado.get("Carga Inicial Aplicada") != "sim":
            return
        status = str(resultado.get("Status") or "sucesso")
        if status == "bloqueado_consumo_indevido":
            novo_status = "bloqueado_consumo_indevido"
        elif status.startswith("erro"):
            novo_status = "erro"
        else:
            novo_status = "concluida"
        self.db.set_carga_inicial_status(cliente["cnpj"], novo_status, fim=datetime.utcnow().isoformat())
        resultado["Carga Inicial Status"] = novo_status

    def _empresa_base_dir(self, cliente: dict, info: Any | None = None) -> Path:
        razao = sanitize_filename(str(cliente.get("razao_social", cliente["cnpj"]))[:80])
        periodo_label = label_mes_info(info, self.periodo) if info is not None else label_mes_documento(None, self.periodo)
        return self.download_dir / f"{razao}_{cliente['cnpj']}" / periodo_label

    def _build_filename(self, info, nsu: str | None, origem: str) -> str:
        dt_part = info.data_documento.date().isoformat() if info.data_documento else "sem_data"
        chave = sanitize_filename(info.chave or "sem_chave")
        n_nf = sanitize_filename(info.numero or "sem_numero")
        serie = sanitize_filename(info.serie or "sem_serie")
        tipo = sanitize_filename(info.tipo_xml or "xml")
        nsu_part = f"NSU{str(nsu).zfill(15)}" if nsu else "EXT"
        origem_part = sanitize_filename(origem)[:30]
        return f"{dt_part}_{chave}_NF{n_nf}_S{serie}_{tipo}_{nsu_part}_{origem_part}.xml"

    def _record_db(self, cliente: dict, info, nsu: str | None, origem: str, caminho: Path | None, status: str, justificativa: str | None = None) -> None:
        self.db.inserir_documento({
            "cnpj_cliente": cliente["cnpj"],
            "chave": info.chave,
            "nsu": str(nsu).zfill(15) if nsu else "",
            "schema": info.schema,
            "tipo_xml": info.tipo_xml,
            "classificacao": info.classificacao.value,
            "origem": origem,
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
            "caminho_arquivo": str(caminho) if caminho else "",
            "status": status,
            "justificativa": justificativa or info.origem_justificativa,
        })

    def _mover_resumo_substituido(self, cliente: dict, resumo: dict, resultado: dict[str, Any]) -> None:
        old_path = Path(resumo.get("caminho_arquivo") or "")
        if not old_path.exists():
            self.db.marcar_documento_status(int(resumo["id"]), "substituido", "Resumo substituído por XML completo.")
            resultado["Resumos Substituidos por ProcNFe"] += 1
            return
        # Mantém o resumo substituído dentro da mesma competência em que ele estava salvo.
        # Isso evita voltar para TODOS_PERIODOS ou para uma pasta fixa da execução.
        try:
            destino_dir = old_path.parent.parent / "duplicados" / "resumos_substituidos"
        except Exception:
            destino_dir = self._empresa_base_dir(cliente) / "duplicados" / "resumos_substituidos"
        ensure_dir(destino_dir)
        new_path = destino_dir / old_path.name
        if new_path.exists():
            new_path = destino_dir / f"{old_path.stem}_{int(time.time())}{old_path.suffix}"
        shutil.move(str(old_path), str(new_path))
        self.db.marcar_documento_status(int(resumo["id"]), "substituido", "Resumo substituído por XML completo.", str(new_path))
        resultado["Resumos Substituidos por ProcNFe"] += 1

    def _pasta_destino_nota_v8(self, info) -> str:
        """Define a pasta final SOMENTE para XML completo de autorização.

        Resultado esperado:
        - compras_modelo_55
        - compras_modelo_65
        - vendas_modelo_55
        - vendas_modelo_65
        """
        modelo = str(getattr(info, "modelo", "") or "").strip()
        if info.classificacao == XmlClassificacao.ENTRADA_COMPLETA:
            return f"compras_modelo_{modelo}"
        if info.classificacao == XmlClassificacao.SAIDA_COMPLETA:
            return f"vendas_modelo_{modelo}"
        return "ignorados"

    def _contabilizar_nota_v8(self, info, resultado: dict[str, Any], origem: str) -> None:
        modelo = str(getattr(info, "modelo", "") or "").strip()
        if info.classificacao == XmlClassificacao.ENTRADA_COMPLETA:
            resultado["XML Completo Entrada"] += 1
            if modelo == "55":
                resultado["Compras Modelo 55"] += 1
            elif modelo == "65":
                resultado["Compras Modelo 65"] += 1
        elif info.classificacao == XmlClassificacao.SAIDA_COMPLETA:
            if origem == "distribuicao_dfe":
                resultado["XML Completo Saida DFe"] += 1
            else:
                resultado["XML Completo Saida Fonte Externa"] += 1
            if modelo == "55":
                resultado["Vendas Modelo 55"] += 1
            elif modelo == "65":
                resultado["Vendas Modelo 65"] += 1

    def _is_evento_cancelamento(self, info) -> bool:
        """Retorna True para evento de cancelamento de NF-e/NFC-e.

        A NF-e autorizada continua com protNFe/cStat=100 dentro do nfeProc.
        O cancelamento vem separado em procEventoNFe/resEvento com tpEvento=110111.
        Quando houver cStat do evento, aceitamos como cancelamento efetivo apenas
        eventos registrados/vinculados ou homologados fora do prazo: 135/155.
        """
        if not getattr(info, "is_evento", False):
            return False
        if str(getattr(info, "evento_tipo", "") or "").strip() != "110111":
            return False
        cstat = str(getattr(info, "evento_cstat", "") or "").strip()
        if cstat:
            return cstat in {"135", "155"}
        # Em alguns resEvento distribuídos o status pode vir incompleto. Se o tipo é
        # 110111 e a SEFAZ distribuiu o evento ao interessado, tratamos como sinal
        # suficiente para não deixar o XML da nota na pasta final.
        return True

    def _mover_xml_cancelado_se_salvo(self, cliente: dict, info, resultado: dict[str, Any]) -> None:
        """Move XML completo já salvo para área de quarentena quando chega evento de cancelamento."""
        docs = self.db.buscar_documentos_completos_salvos_por_chave(cliente["cnpj"], info.chave)
        if not docs:
            return
        for doc in docs:
            old_path = Path(doc.get("caminho_arquivo") or "")
            new_path_str = str(old_path)
            if old_path.exists():
                # Não deixa a nota cancelada dentro de compras_modelo_55/vendas_modelo_55.
                # Move para pasta de auditoria fora das pastas finais úteis.
                destino_dir = self.download_dir / "_canceladas_ignoradas" / f"{sanitize_filename(cliente.get('razao_social', cliente['cnpj']))}_{cliente['cnpj']}" / label_mes_info(info, self.periodo)
                ensure_dir(destino_dir)
                new_path = destino_dir / old_path.name
                if new_path.exists():
                    new_path = destino_dir / f"{new_path.stem}_{int(time.time())}{new_path.suffix}"
                shutil.move(str(old_path), str(new_path))
                new_path_str = str(new_path)
                resultado["Notas Canceladas Movidas"] += 1
            self.db.marcar_documento_status(
                int(doc["id"]),
                "cancelado",
                "XML completo removido das pastas finais porque foi detectado evento de cancelamento tpEvento=110111.",
                new_path_str,
            )

    def _registrar_evento_cancelamento(self, cliente: dict, info, resultado: dict[str, Any], nsu: str | None, origem: str) -> None:
        if not self._is_evento_cancelamento(info):
            return
        inseriu = self.db.registrar_nota_cancelada({
            "cnpj_empresa": cliente["cnpj"],
            "chave_nfe": info.chave,
            "modelo": info.modelo or (info.chave[20:22] if info.chave and len(info.chave) >= 22 else ""),
            "data_evento": _dt_iso(getattr(info, "data_documento", None)),
            "evento_tipo": info.evento_tipo,
            "evento_seq": info.evento_seq,
            "evento_cstat": getattr(info, "evento_cstat", ""),
            "evento_motivo": getattr(info, "evento_xmotivo", ""),
            "nsu": str(nsu).zfill(15) if nsu else "",
            "origem": origem,
        })
        if inseriu:
            resultado["Cancelamentos Detectados"] += 1
        self._mover_xml_cancelado_se_salvo(cliente, info, resultado)

    def _save_classified_xml(
        self,
        cliente: dict,
        xml_bytes: bytes,
        info,
        resultado: dict[str, Any],
        nsu: str | None,
        origem: str,
    ) -> Path | None:
        """V8: salva somente XML completo de NF-e/NFC-e, modelos 55 e 65.

        Não salva:
        - resNFe;
        - resEvento;
        - procEventoNFe;
        - XML de outro modelo;
        - XML sem autorização completa.
        """
        if not dentro_periodo_info(info, self.periodo):
            resultado["Docs Fora do Periodo"] += 1
            ref = data_referencia_contabil_info(info)
            detalhe_ref = f" Referência contábil usada: {_dt_iso(ref)}." if ref else " Referência contábil não identificada."
            self._record_db(cliente, info, nsu, origem, None, "fora_periodo", "Documento fora do período contábil solicitado." + detalhe_ref)
            return None

        # Regra central da V8: objetivo é compras/vendas reais, não insumos técnicos.
        if info.is_resumo_nfe:
            resultado["Resumos Ignorados"] += 1
            inseriu = self.db.upsert_pendencia_manifestacao({
                "cnpj_empresa": cliente["cnpj"],
                "chave_nfe": info.chave,
                "modelo": info.modelo,
                "data_emissao": _dt_iso(info.data_documento),
                "cnpj_emitente": info.emit_cnpj or info.chave_emit_cnpj,
                "cnpj_destinatario": info.dest_cnpj,
                "valor_total": info.valor_total,
                "origem": origem,
                "status": "pendente",
                "nsu": str(nsu).zfill(15) if nsu else "",
                "motivo": "Resumo recebido na Distribuição DF-e. Aguardando manifestação/reconsulta para tentar obter XML completo."
            })
            if inseriu:
                resultado["Pendencias Manifestacao Registradas"] += 1
            else:
                resultado["Pendencias Manifestacao Duplicadas"] += 1
            self._record_db(
                cliente, info, nsu, origem, None, "ignorado",
                "V8.1 não salva resNFe em downloads. Resumo registrado como pendência de manifestação/reconsulta."
            )
            return None

        if info.is_evento:
            # V8.3: evento não vai para downloads, mas cancelamento precisa ser
            # registrado para impedir/retirar a nota completa da pasta final.
            self._registrar_evento_cancelamento(cliente, info, resultado, nsu, origem)
            resultado["Eventos Ignorados"] += 1
            self._record_db(
                cliente, info, nsu, origem, None, "ignorado",
                "V8.3 não salva evento. Se for cancelamento tpEvento=110111, apenas registra a chave para excluir a nota completa das pastas finais."
            )
            return None

        if not info.is_nfe_completa:
            resultado["Outros XML Ignorados"] += 1
            self._record_db(
                cliente, info, nsu, origem, None, "ignorado",
                "V8 ignora XML que não seja autorização completa de NF-e/NFC-e."
            )
            return None

        modelo = str(info.modelo or "").strip()
        if modelo not in MODELOS_NOTA_PERMITIDOS:
            resultado["XMLs Ignorados Modelo Diferente"] += 1
            self._record_db(
                cliente, info, nsu, origem, None, "ignorado",
                f"V8 salva somente modelos 55 e 65. Modelo identificado: {modelo or 'vazio'}."
            )
            return None

        if self.db.nota_cancelada_existe(cliente["cnpj"], info.chave):
            resultado["Notas Canceladas Ignoradas"] += 1
            self._record_db(
                cliente, info, nsu, origem, None, "cancelado",
                "XML completo modelo 55/65 ignorado porque existe evento de cancelamento registrado para a chave."
            )
            return None

        classificacao = info.classificacao.value
        if self.db.documento_salvo_existe(cliente["cnpj"], info.chave, classificacao):
            resultado["Duplicados Ignorados"] += 1
            self._record_db(cliente, info, nsu, origem, None, "duplicado", "XML completo duplicado ignorado.")
            return None

        base = self._empresa_base_dir(cliente, info) / self._pasta_destino_nota_v8(info)
        ensure_dir(base)
        filename = self._build_filename(info, nsu, origem)
        path = base / filename
        if path.exists():
            path = base / f"{path.stem}_{int(time.time())}{path.suffix}"
        path.write_bytes(xml_bytes)
        self._record_db(cliente, info, nsu, origem, path, "salvo")
        self._contabilizar_nota_v8(info, resultado, origem)
        return path

    def _extrair_docs(self, retorno: dict) -> list[dict]:
        docs = retorno.get("nfeDistDFeInteresseResult", {}).get("retDistDFeInt", {}).get("loteDistDFeInt", {}).get("docZip", [])
        if isinstance(docs, dict):
            return [docs]
        if isinstance(docs, list):
            return docs
        return []

    def _processar_doczip(self, cliente: dict, doc: dict, resultado: dict[str, Any]) -> None:
        schema = doc.get("@schema", "")
        nsu = doc.get("@NSU", "")
        try:
            xml = decode_doczip_base64(doc.get("#text", ""))
            info = XmlClassifier.classificar(xml, cliente["cnpj"], schema=schema)
            resultado["Docs Recebidos SEFAZ"] += 1
            self._save_classified_xml(cliente, xml, info, resultado, nsu=nsu, origem="distribuicao_dfe")
        except Exception as exc:
            resultado["Docs Com Erro"] += 1
            logger.exception("Falha ao processar docZip CNPJ={} NSU={} schema={}: {}", cliente["cnpj"], nsu, schema, exc)

    def _formatar_bloqueio_ate(self, value: str | None) -> str:
        if not value:
            return ""
        try:
            dt = datetime.fromisoformat(str(value))
            return dt.strftime("%d/%m/%Y %H:%M:%S") + " UTC"
        except Exception:
            return str(value)

    def _resultado_bloqueado_sefaz(self, cliente: dict, bloqueio: dict[str, Any]) -> dict[str, Any]:
        resultado = self._base_resultado(cliente)
        resultado["Status"] = "aguardando_liberacao_sefaz"
        resultado["Ultimo cStat"] = str(bloqueio.get("cstat") or "656")
        resultado["Ultimo Motivo"] = str(bloqueio.get("motivo") or "Consumo indevido")
        resultado["NSU Final"] = str(bloqueio.get("ult_nsu") or resultado.get("NSU Final") or "0").zfill(15)
        resultado["maxNSU"] = str(bloqueio.get("max_nsu") or "0").zfill(15)
        resultado["Bloqueio SEFAZ Ativo"] = "sim"
        resultado["Bloqueado Ate"] = self._formatar_bloqueio_ate(bloqueio.get("bloqueado_ate"))
        resultado["Bloqueio Motivo"] = str(bloqueio.get("motivo") or "")
        resultado["Avisos"] = (
            "Empresa pulada automaticamente: existe bloqueio SEFAZ ativo por cStat 656. "
            f"Nova consulta somente após {resultado['Bloqueado Ate']}. "
            "As demais empresas continuam sendo processadas normalmente."
        )
        return resultado

    def processar_distribuicao_cliente(self, cliente: dict) -> dict[str, Any]:
        if self.respeitar_bloqueio_sefaz:
            bloqueio = self.db.get_bloqueio_sefaz_ativo(cliente["cnpj"])
            if bloqueio:
                logger.warning(
                    "Consulta pulada por bloqueio SEFAZ ativo CNPJ={} bloqueado_ate={} motivo={}",
                    cliente["cnpj"], bloqueio.get("bloqueado_ate"), bloqueio.get("motivo")
                )
                return self._resultado_bloqueado_sefaz(cliente, bloqueio)

        cert = CertificateHandler.load_pfx(cliente["caminho_certificado_pfx"], cliente.get("senha_certificado", ""))
        dist = NFeDistribuicaoDFeClient(
            cert.cert_pem,
            cert.private_key_pem,
            uf=cliente.get("uf", ""),
            homologacao=self.homologacao,
        )

        periodo_original = self.periodo
        periodo_efetivo = self._periodo_efetivo_cliente(cliente)
        carga_inicial = self._cliente_deve_carga_inicial(cliente)
        self.periodo = periodo_efetivo
        if carga_inicial:
            self._marcar_carga_inicial_inicio(cliente)

        ult_nsu_inicial = self.db.get_ult_nsu(cliente["cnpj"], "distribuicao")
        ult_nsu = ult_nsu_inicial
        resultado = self._base_resultado(cliente)
        if periodo_efetivo:
            resultado["Periodo Inicial"] = periodo_efetivo.inicial.isoformat()
            resultado["Periodo Final"] = periodo_efetivo.final.isoformat()
        resultado["NSU Inicial"] = str(ult_nsu_inicial).zfill(15)
        resultado["Carga Inicial Aplicada"] = "sim" if carga_inicial else "nao"

        try:
            for _ in range(self.max_consultas_por_empresa):
                retorno = dist.consultar_distribuicao(cliente["cnpj"], ult_nsu=ult_nsu)
                diag = retorno.get("__diagnostico") or extrair_diagnostico_retorno(retorno)
                resultado["Consultas Realizadas"] += 1
                resultado["Ultimo cStat"] = diag.get("cStat", "")
                resultado["Ultimo Motivo"] = diag.get("xMotivo", "")
                resultado["maxNSU"] = diag.get("maxNSU", "")

                cstat = str(diag.get("cStat", "")).strip()
                novo_ult_nsu = str(diag.get("ultNSU", ult_nsu)).zfill(15)
                max_nsu = str(diag.get("maxNSU", "0")).zfill(15)

                # Anticonsumo indevido: sempre preserva o ultNSU retornado pela SEFAZ quando ele avança.
                if novo_ult_nsu != str(ult_nsu).zfill(15) and novo_ult_nsu != "000000000000000":
                    self.db.set_ult_nsu(cliente["cnpj"], "distribuicao", novo_ult_nsu)
                resultado["NSU Final"] = novo_ult_nsu

                if cstat == "656":
                    bloqueado_ate = self.db.registrar_bloqueio_sefaz(
                        cliente["cnpj"],
                        cstat="656",
                        motivo=str(diag.get("xMotivo", "Consumo indevido")),
                        ult_nsu=novo_ult_nsu,
                        max_nsu=max_nsu,
                        minutos=65,
                    )
                    resultado["Status"] = "bloqueado_consumo_indevido"
                    resultado["Bloqueio SEFAZ Ativo"] = "sim"
                    resultado["Bloqueado Ate"] = self._formatar_bloqueio_ate(bloqueado_ate)
                    resultado["Bloqueio Motivo"] = str(diag.get("xMotivo", ""))
                    resultado["Avisos"] = (
                        "SEFAZ retornou cStat 656 - Consumo Indevido. "
                        "O sistema registrou bloqueio temporário e NÃO fará retry. "
                        f"Empresa será pulada automaticamente até {resultado['Bloqueado Ate']}. "
                        f"NSU salvo para a próxima execução: {novo_ult_nsu}."
                    )
                    break

                if cstat in {"137", "138"}:
                    self.db.limpar_bloqueio_sefaz(cliente["cnpj"])

                if cstat not in {"137", "138"}:
                    resultado["Status"] = "erro_sefaz"
                    resultado["Erros"] = f"SEFAZ retornou cStat={cstat} - {diag.get('xMotivo', '')}"
                    break

                for doc in self._extrair_docs(retorno):
                    self._processar_doczip(cliente, doc, resultado)

                # V8.5: em carga inicial/sincronização completa, cStat 137 nem sempre
                # significa fim da varredura. Há casos reais em que a SEFAZ responde
                # 137 com ultNSU menor que maxNSU. Nesse cenário o lote atual veio
                # vazio, mas ainda existem NSUs posteriores a consultar.
                # Regra correta:
                # - 138: processa documentos e continua enquanto ultNSU < maxNSU;
                # - 137 + ultNSU < maxNSU: atualiza ultNSU e continua;
                # - 137 + ultNSU == maxNSU: encerra;
                # - evita loop se a SEFAZ não avançar o ultNSU.
                if cstat == "137":
                    resultado["Lotes 137 Vazios"] += 1
                    if (
                        max_nsu != "000000000000000"
                        and novo_ult_nsu < max_nsu
                        and novo_ult_nsu != str(ult_nsu).zfill(15)
                    ):
                        resultado["Continua Apos 137 Parcial"] += 1
                        logger.info(
                            "cStat 137 parcial CNPJ={} ultNSU={} maxNSU={}. Continuando varredura a partir do ultNSU retornado.",
                            cliente["cnpj"], novo_ult_nsu, max_nsu
                        )
                        ult_nsu = novo_ult_nsu
                        time.sleep(self.pausa_entre_consultas)
                        continue
                    break

                if max_nsu != "000000000000000" and novo_ult_nsu >= max_nsu:
                    break
                if novo_ult_nsu == str(ult_nsu).zfill(15):
                    break
                ult_nsu = novo_ult_nsu
                time.sleep(self.pausa_entre_consultas)

            if resultado["Consultas Realizadas"] >= self.max_consultas_por_empresa:
                resultado["Status"] = "parcial"
                resultado["Avisos"] = f"Atingiu limite de {self.max_consultas_por_empresa} consultas para evitar loop/consumo indevido."

            if carga_inicial:
                self._marcar_carga_inicial_fim(cliente, resultado)
            return resultado
        finally:
            self.periodo = periodo_original

    def _processar_cliente_seguro(self, cliente: dict) -> dict[str, Any]:
        try:
            return self.processar_distribuicao_cliente(cliente)
        except Exception as exc:
            logger.exception("Erro ao processar distribuição CNPJ={}: {}", cliente.get("cnpj"), exc)
            res = self._base_resultado(cliente)
            res["Status"] = "erro"
            res["Erros"] = str(exc)
            return res

    def _merge_resultados(self, base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
        campos_override = {"NSU Final", "maxNSU", "Ultimo cStat", "Ultimo Motivo", "Bloqueio SEFAZ Ativo", "Bloqueado Ate", "Bloqueio Motivo"}
        for k, v in extra.items():
            if k in {"CNPJ", "Razao Social", "UF", "Periodo Inicial", "Periodo Final", "Ambiente"}:
                continue
            if k in campos_override:
                base[k] = v
            elif isinstance(v, int) and isinstance(base.get(k), int):
                base[k] += v
            elif k in {"Avisos", "Erros"} and v:
                base[k] = (str(base.get(k, "")).strip() + " | " + str(v).strip()).strip(" |")
            elif k == "Status":
                if base.get("Status") == "sucesso" and v != "sucesso":
                    base[k] = v
            elif v and not base.get(k):
                base[k] = v
        return base

    def importar_saidas_fonte_externa(self, clientes: list[dict], fonte: Path, resultados_por_cnpj: dict[str, dict[str, Any]]) -> None:
        """V8.4: importa SOMENTE VENDAS completas modelo 55/65 por fonte externa.

        Fonte externa aceita: ZIP, pasta ou XML baixado de Portal SEFAZ/NFeWeb, ERP,
        emissor próprio ou backup do cliente.

        Regra contábil fechada:
        - salva apenas XML completo de autorização cujo emit/CNPJ seja empresa cadastrada;
        - modelo permitido: 55 ou 65;
        - eventos não são salvos em downloads, mas cancelamentos tpEvento=110111 são
          usados para impedir/remover a nota completa das pastas finais;
        - XML de compra encontrado dentro da fonte de saídas é ignorado neste módulo.
        """
        logger.info("Importando VENDAS 55/65 por fonte externa: {}", fonte)
        leitor = SaidasFonteExterna(fonte)
        clientes_por_cnpj = {normalizar_cnpj(c["cnpj"]): c for c in clientes}

        for item in leitor.iter_xmls():
            try:
                # Classificação preliminar sem cliente: identifica emitente real ou
                # emitente inferido pela chave. Para eventos, normalmente só a chave
                # permite vincular o XML à empresa emitente.
                info_pre = XmlClassifier.classificar(item.conteudo, "00000000000000", schema="fonte_externa_vendas")
                emit_ou_chave = normalizar_cnpj(info_pre.emit_cnpj or info_pre.chave_emit_cnpj)
                cliente = clientes_por_cnpj.get(emit_ou_chave)

                if not cliente:
                    # Não usamos dest/CNPJ aqui de propósito. Este módulo é de VENDAS.
                    # Se o CNPJ cadastrado aparecer como destinatário, o XML é compra e
                    # não deve cair em vendas_modelo_55/65.
                    logger.debug(
                        "XML externo ignorado no módulo de vendas: emit/chave_emit não cadastrado. origem={} emit={} chave_emit={} dest={}",
                        item.origem, info_pre.emit_cnpj, info_pre.chave_emit_cnpj, info_pre.dest_cnpj
                    )
                    continue

                res = resultados_por_cnpj[cliente["cnpj"]]
                res["Arquivos Externos Lidos"] += 1
                info = XmlClassifier.classificar(item.conteudo, cliente["cnpj"], schema="fonte_externa_vendas")

                # Blindagem: em módulo de saídas, XML completo precisa ser SAIDA_COMPLETA.
                # Evento só entra para controle de cancelamento se a chave for da empresa.
                if info.is_nfe_completa and info.classificacao != XmlClassificacao.SAIDA_COMPLETA:
                    res["Arquivos Externos Ignorados"] += 1
                    res["Vendas Externas Ignoradas Nao Emitidas Pela Empresa"] += 1
                    self._record_db(
                        cliente, info, None, "fonte_externa_vendas", None, "ignorado",
                        "XML completo ignorado no módulo de vendas porque emit/CNPJ não é a empresa cadastrada."
                    )
                    continue

                if info.is_evento and normalizar_cnpj(info.chave_emit_cnpj) != cliente["cnpj"]:
                    res["Arquivos Externos Ignorados"] += 1
                    res["Vendas Externas Ignoradas Nao Emitidas Pela Empresa"] += 1
                    self._record_db(
                        cliente, info, None, "fonte_externa_vendas", None, "ignorado",
                        "Evento ignorado no módulo de vendas porque a chave não foi emitida pela empresa cadastrada."
                    )
                    continue

                before_saved = res["Vendas Modelo 55"] + res["Vendas Modelo 65"]
                self._save_classified_xml(cliente, item.conteudo, info, res, nsu=None, origem="fonte_externa_vendas")
                after_saved = res["Vendas Modelo 55"] + res["Vendas Modelo 65"]
                if after_saved == before_saved:
                    res["Arquivos Externos Ignorados"] += 1
            except Exception as exc:
                logger.exception("Erro importando XML externo de vendas {}: {}", item.origem, exc)

    def processar_empresas(self, operacao: str, cnpj_especifico: str | None = None, fonte_saidas: Path | None = None) -> None:
        clientes = self.db.fetch_clientes()
        if cnpj_especifico:
            cnpj_norm = normalizar_cnpj(cnpj_especifico)
            clientes = [c for c in clientes if c["cnpj"] == cnpj_norm]
        if not clientes:
            raise RuntimeError("Nenhuma empresa cadastrada/encontrada para processar.")

        resultados_por_cnpj: dict[str, dict[str, Any]] = {c["cnpj"]: self._base_resultado(c) for c in clientes}

        usar_distribuicao = operacao in {"entradas", "ambos", "empresa", "atualizar_todos"}
        usar_saidas = operacao in {"saidas", "ambos", "empresa"}

        if usar_distribuicao:
            with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                futures = {executor.submit(self._processar_cliente_seguro, c): c for c in clientes}
                for future in tqdm(as_completed(futures), total=len(futures), desc="Distribuição DFe"):
                    res = future.result()
                    resultados_por_cnpj[res["CNPJ"]] = self._merge_resultados(resultados_por_cnpj[res["CNPJ"]], res)

        if usar_saidas:
            if fonte_saidas:
                self.importar_saidas_fonte_externa(clientes, fonte_saidas, resultados_por_cnpj)
            else:
                aviso = "V8.4 salva entradas via Distribuição DFe e VENDAS somente por fonte externa. Para vendas modelo 55/65, informe --fonte-saidas/--fonte-xmls com ZIP, pasta ou XML completo baixado do Portal/ERP/emissor. Resumos/eventos não entram nas pastas finais."
                for res in resultados_por_cnpj.values():
                    res["Avisos"] = (res.get("Avisos", "") + " | " + aviso).strip(" |")
                    if operacao == "saidas":
                        res["Status"] = "pendente_fonte_saidas"

        resultados = list(resultados_por_cnpj.values())
        for res in resultados:
            total_notas = (
                int(res.get("Compras Modelo 55") or 0) +
                int(res.get("Compras Modelo 65") or 0) +
                int(res.get("Vendas Modelo 55") or 0) +
                int(res.get("Vendas Modelo 65") or 0)
            )
            if total_notas == 0 and int(res.get("Docs Recebidos SEFAZ") or 0) > 0:
                res["Status"] = "sem_xml_completo"
                aviso_v8 = "A SEFAZ retornou documentos, mas eram resumos/eventos/outros. V8 não salva esses arquivos. Resultado contábil de compras/vendas completas = zero."
                res["Avisos"] = (str(res.get("Avisos") or "") + " | " + aviso_v8).strip(" |")
        df = pd.DataFrame(resultados)
        report_path = self.reports_dir / "relatorio_execucao.xlsx"
        ensure_dir(report_path.parent)
        with pd.ExcelWriter(report_path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Resumo")
            ws = writer.book["Resumo"]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for col_cells in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col_cells)
                ws.column_dimensions[col_cells[0].column_letter].width = min(max(max_len + 2, 12), 55)
        compact_old_xmls(self.download_dir)


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Downloader NF-e V8.6: entradas via DFe + Manifestação do Destinatário 210210. Salva somente XML completo; eventos só controlam cancelamento.")
    parser.add_argument("--excel", type=Path, help="Planilha de clientes")
    parser.add_argument("--acao", choices=["entradas", "saidas", "ambos", "empresa", "atualizar_todos", "manifestar"], required=True)
    parser.add_argument("--cnpj", type=str, help="CNPJ específico para --acao empresa")
    parser.add_argument("--fonte-saidas", "--fonte-xmls", dest="fonte_saidas", type=Path, help="Pasta, ZIP ou XML com XMLs completos de VENDAS 55/65 exportados por Portal/ERP/emissor")
    parser.add_argument("--homologacao", action="store_true")
    parser.add_argument("--data-inicial", type=str, help="Data inicial DD/MM/AAAA ou AAAA-MM-DD. Default: 1º dia do mês anterior.")
    parser.add_argument("--data-final", type=str, help="Data final DD/MM/AAAA ou AAAA-MM-DD. Default: último dia do mês anterior.")
    parser.add_argument("--todos-periodos", action="store_true", help="Não filtra por data de emissão/recebimento.")
    parser.add_argument("--carga-inicial", action="store_true", help="Força carga inicial da empresa desde a data de início histórico até hoje.")
    parser.add_argument("--sem-carga-inicial-auto", action="store_true", help="Desativa a carga inicial automática de empresas novas/pendentes.")
    parser.add_argument("--data-inicio-historico", type=str, default="01/01/2026", help="Data inicial da carga histórica. Padrão: 01/01/2026.")
    parser.add_argument("--max-workers", type=int, default=3)
    parser.add_argument("--max-consultas", type=int, default=200)
    parser.add_argument("--download-dir", type=Path, default=Path("downloads"), help="Pasta raiz para salvar XMLs baixados/importados")
    parser.add_argument("--forcar-consulta-bloqueada", action="store_true", help="Ignora bloqueio local cStat 656. Não recomendado; pode renovar o bloqueio SEFAZ.")
    return parser


if __name__ == "__main__":
    print(f"NF-e Downloader | {APP_VERSION}")
    print("V8.6: Manifestação do Destinatário 210210 + bloqueio SEFAZ + loop NSU corrigido. Salva somente XML completo 55/65.")
    args = build_cli().parse_args()

    if args.acao == "manifestar":
        from services.manifestacao_service import ManifestacaoService
        db_path = Path("database/nfe_downloader.db")
        download_dir = args.download_dir if hasattr(args, "download_dir") else Path("downloads")
        db = DBHandler(db_path)
        clientes = db.fetch_clientes()
        if not clientes:
            print("Nenhuma empresa cadastrada.")
        else:
            svc = ManifestacaoService(download_dir, db_path, homologacao=args.homologacao)
            for cliente in clientes:
                pendencias = db.count_pendencias_manifestacao(cnpj=cliente["cnpj"])
                if pendencias == 0:
                    print(f"[Manif] {cliente.get('razao_social', cliente['cnpj'])}: sem pendências.")
                    continue
                print(f"[Manif] {cliente.get('razao_social', cliente['cnpj'])}: {pendencias} pendência(s)...")
                res = svc.processar_pendencias_empresa(
                    cliente,
                    tipo_evento="210210",
                    max_items=50,
                    log_callback=print,
                )
                print(f"  -> manifestadas={res['manifestadas']} resolvidas={res['resolvidas']} erros={res['erros']} rejeitadas={res['rejeitadas']}")
        import sys
        sys.exit(0)

    periodo = montar_periodo(args.data_inicial, args.data_final, args.todos_periodos)
    if periodo:
        print(f"Período contábil: {periodo.inicial.strftime('%d/%m/%Y')} a {periodo.final.strftime('%d/%m/%Y')}")
    else:
        print("Período contábil: TODOS OS PERIODOS")

    data_inicio_hist = parse_data_br_ou_iso(args.data_inicio_historico) or DATA_INICIO_HISTORICO_PADRAO
    app = NFeDownloader(
        homologacao=args.homologacao,
        download_dir=args.download_dir,
        periodo=periodo,
        max_workers=max(1, args.max_workers),
        max_consultas_por_empresa=max(1, args.max_consultas),
        carga_inicial_auto=not args.sem_carga_inicial_auto,
        forcar_carga_inicial=args.carga_inicial,
        data_inicio_historico=data_inicio_hist,
        respeitar_bloqueio_sefaz=not args.forcar_consulta_bloqueada,
    )
    if args.excel:
        app.cadastrar_empresas_excel(args.excel)
    cnpj = args.cnpj if args.acao == "empresa" else None
    operacao = "empresa" if args.acao == "empresa" else args.acao
    app.processar_empresas(operacao, cnpj_especifico=cnpj, fonte_saidas=args.fonte_saidas)
