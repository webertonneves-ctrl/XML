from __future__ import annotations

import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    import customtkinter as ctk
except Exception as exc:  # fallback amigável
    raise SystemExit(
        "customtkinter não está instalado. Rode INSTALAR_E_TESTAR.bat ou: pip install customtkinter"
    ) from exc

from repositories.activity_repository import ActivityRepository
from repositories.company_repository import CompanyRepository
from repositories.settings_repository import AppSettings, SettingsRepository
from services.execution_service import ExecutionService

APP_TITLE = "NF-e Downloader V8.6 PRO"


class CompanyDialog(ctk.CTkToplevel):
    def __init__(self, master, repo: CompanyRepository, company: dict | None = None, on_saved=None):
        super().__init__(master)
        self.repo = repo
        self.company = company or {}
        self.on_saved = on_saved
        self.title("Empresa")
        self.geometry("720x430")
        self.grab_set()

        self.entries: dict[str, ctk.CTkEntry] = {}
        fields = [
            ("Razão Social", "razao_social"),
            ("CNPJ", "cnpj"),
            ("UF", "uf"),
            ("Caminho Certificado PFX", "caminho_certificado_pfx"),
            ("Senha Certificado", "senha_certificado"),
            ("Data Início Histórico", "data_inicio_historico"),
        ]
        for i, (label, key) in enumerate(fields):
            ctk.CTkLabel(self, text=label).grid(row=i, column=0, sticky="w", padx=18, pady=(18 if i == 0 else 8, 6))
            entry = ctk.CTkEntry(self, width=470, show="*" if key == "senha_certificado" else None)
            entry.grid(row=i, column=1, sticky="ew", padx=12, pady=(18 if i == 0 else 8, 6))
            entry.insert(0, str(self.company.get(key, "2026-01-01" if key == "data_inicio_historico" else "")))
            self.entries[key] = entry
            if key == "caminho_certificado_pfx":
                ctk.CTkButton(self, text="Procurar", width=90, command=self._browse_pfx).grid(row=i, column=2, padx=8)

        self.grid_columnconfigure(1, weight=1)
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=len(fields), column=0, columnspan=3, sticky="e", padx=18, pady=22)
        ctk.CTkButton(btns, text="Cancelar", fg_color="#666666", command=self.destroy).pack(side="right", padx=6)
        ctk.CTkButton(btns, text="Salvar", command=self._save).pack(side="right", padx=6)

    def _browse_pfx(self):
        path = filedialog.askopenfilename(title="Selecione o certificado A1", filetypes=[("Certificado PFX/P12", "*.pfx *.p12"), ("Todos", "*.*")])
        if path:
            self.entries["caminho_certificado_pfx"].delete(0, "end")
            self.entries["caminho_certificado_pfx"].insert(0, path)

    def _save(self):
        try:
            self.repo.save_company(
                razao_social=self.entries["razao_social"].get(),
                cnpj=self.entries["cnpj"].get(),
                uf=self.entries["uf"].get(),
                caminho_certificado_pfx=self.entries["caminho_certificado_pfx"].get(),
                senha_certificado=self.entries["senha_certificado"].get(),
                data_inicio_historico=self.entries["data_inicio_historico"].get(),
            )
            if self.on_saved:
                self.on_saved()
            self.destroy()
        except Exception as exc:
            messagebox.showerror("Erro ao salvar empresa", str(exc))


class NFeDownloaderGUI(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title(APP_TITLE)
        self.geometry("1180x760")
        self.minsize(1060, 680)

        self.settings_repo = SettingsRepository()
        self.company_repo = CompanyRepository()
        self.activity_repo = ActivityRepository()
        self.execution_service = ExecutionService(self.settings_repo, self.activity_repo)
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.running = False

        self._build_layout()
        self._load_settings_to_ui()
        self.refresh_all()
        self.after(400, self._poll_logs)
        self.after(5000, self._auto_refresh)

    def _build_layout(self):
        header = ctk.CTkFrame(self, height=72)
        header.pack(fill="x", padx=16, pady=(16, 8))
        ctk.CTkLabel(header, text="NF-e Downloader V8.6 PRO", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left", padx=18)
        self.status_label = ctk.CTkLabel(header, text="Status: pronto", font=ctk.CTkFont(size=14))
        self.status_label.pack(side="left", padx=22)
        self.run_button = ctk.CTkButton(header, text="Executar Agora", width=160, height=38, command=self.run_now)
        self.run_button.pack(side="right", padx=12)
        ctk.CTkButton(header, text="Abrir Downloads", width=130, command=self.open_downloads).pack(side="right", padx=6)
        ctk.CTkButton(header, text="Atualizar", width=100, command=self.refresh_all).pack(side="right", padx=6)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(4, 16))
        self.tab_dashboard = self.tabs.add("Dashboard")
        self.tab_empresas = self.tabs.add("Empresas")
        self.tab_pendencias = self.tabs.add("Pendências")
        self.tab_logs = self.tabs.add("Logs")
        self.tab_config = self.tabs.add("Configurações")
        self.tab_servico = self.tabs.add("Agendamento/Serviço")

        self._build_dashboard()
        self._build_companies()
        self._build_pendencias()
        self._build_logs()
        self._build_config()
        self._build_service_tab()

    def _build_dashboard(self):
        self.cards = {}
        card_frame = ctk.CTkFrame(self.tab_dashboard)
        card_frame.pack(fill="x", padx=12, pady=12)
        for title in ["Empresas", "Entradas XML", "Saídas XML", "Bloqueios SEFAZ", "Pendências Manif.", "Última Execução"]:
            card = ctk.CTkFrame(card_frame, width=200, height=96)
            card.pack(side="left", fill="both", expand=True, padx=8, pady=8)
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13)).pack(anchor="w", padx=14, pady=(12, 2))
            value = ctk.CTkLabel(card, text="-", font=ctk.CTkFont(size=22, weight="bold"))
            value.pack(anchor="w", padx=14, pady=(2, 12))
            self.cards[title] = value

        ctk.CTkLabel(self.tab_dashboard, text="Histórico de Execuções", font=ctk.CTkFont(size=16, weight="bold")).pack(anchor="w", padx=18, pady=(8, 4))
        self.runs_tree = ttk.Treeview(self.tab_dashboard, columns=("inicio", "fim", "origem", "operacao", "status", "mensagem"), show="headings", height=12)
        for col, width in [("inicio", 150), ("fim", 150), ("origem", 100), ("operacao", 110), ("status", 130), ("mensagem", 450)]:
            self.runs_tree.heading(col, text=col.upper())
            self.runs_tree.column(col, width=width, anchor="w")
        self.runs_tree.pack(fill="both", expand=True, padx=18, pady=(4, 16))

    def _build_companies(self):
        toolbar = ctk.CTkFrame(self.tab_empresas)
        toolbar.pack(fill="x", padx=12, pady=12)
        ctk.CTkButton(toolbar, text="Importar Excel", command=self.import_excel).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Cadastrar Manual", command=self.add_company).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Executar Selecionada", command=self.run_selected_company).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Carga Inicial Selecionada", command=self.run_initial_load_selected).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Editar Selecionada", command=self.edit_company).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Excluir", fg_color="#9a2f2f", command=self.delete_company).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Recarregar", command=self.refresh_companies).pack(side="right", padx=6, pady=8)

        self.company_tree = ttk.Treeview(self.tab_empresas, columns=("razao", "cnpj", "uf", "certificado", "nsu", "hist", "status", "bloqueio"), show="headings")
        for col, title, width in [("razao", "RAZÃO SOCIAL", 250), ("cnpj", "CNPJ", 130), ("uf", "UF", 45), ("certificado", "CERTIFICADO", 260), ("nsu", "ÚLTIMO NSU", 110), ("hist", "INÍCIO HIST.", 95), ("status", "CARGA INICIAL", 125), ("bloqueio", "BLOQUEIO SEFAZ", 180)]:
            self.company_tree.heading(col, text=title)
            self.company_tree.column(col, width=width, anchor="w")
        self.company_tree.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _build_pendencias(self):
        # Filter bar
        filter_frame = ctk.CTkFrame(self.tab_pendencias)
        filter_frame.pack(fill="x", padx=12, pady=(12, 4))
        ctk.CTkLabel(filter_frame, text="Empresa:").pack(side="left", padx=(8, 4), pady=8)
        self.pend_empresa_var = ctk.StringVar(value="Todas")
        self.pend_empresa_combo = ctk.CTkComboBox(filter_frame, variable=self.pend_empresa_var, width=260, values=["Todas"])
        self.pend_empresa_combo.pack(side="left", padx=4, pady=8)
        ctk.CTkLabel(filter_frame, text="Status:").pack(side="left", padx=(16, 4), pady=8)
        self.pend_status_var = ctk.StringVar(value="pendente")
        self.pend_status_combo = ctk.CTkComboBox(
            filter_frame,
            variable=self.pend_status_var,
            width=180,
            values=["pendente", "manifestado", "resolvida", "erro_manifestacao", "todos"],
        )
        self.pend_status_combo.pack(side="left", padx=4, pady=8)
        ctk.CTkButton(filter_frame, text="Aplicar", width=90, command=self.refresh_pendencias).pack(side="left", padx=12, pady=8)

        # Treeview
        cols = ("empresa", "cnpj", "chave", "data_emissao", "cnpj_emitente", "valor_total", "nsu", "status")
        self.pend_tree = ttk.Treeview(self.tab_pendencias, columns=cols, show="headings", height=14)
        col_widths = [200, 120, 360, 95, 130, 90, 130, 120]
        for col, width in zip(cols, col_widths):
            self.pend_tree.heading(col, text=col.upper().replace("_", " "))
            self.pend_tree.column(col, width=width, anchor="w")
        self.pend_tree.pack(fill="both", expand=True, padx=18, pady=(4, 4))

        # Action buttons
        btn_frame = ctk.CTkFrame(self.tab_pendencias)
        btn_frame.pack(fill="x", padx=12, pady=(4, 12))
        ctk.CTkButton(btn_frame, text="Manifestar Selecionadas", command=self._manifestar_selecionadas).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(btn_frame, text="Reconsultar Selecionadas", command=self._reconsultar_selecionadas).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(btn_frame, text="Processar Tudo", fg_color="#1a5e1a", command=self._processar_tudo_pendencias).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(btn_frame, text="Atualizar Lista", command=self.refresh_pendencias).pack(side="right", padx=6, pady=8)

    def refresh_pendencias(self):
        status_filter = self.pend_status_var.get()
        empresa_filter = self.pend_empresa_var.get()
        cnpj_filter = None
        if empresa_filter and empresa_filter != "Todas":
            # Extract CNPJ from combo value "Razao Social (CNPJ)"
            import re as _re
            m = _re.search(r"\((\d{14})\)", empresa_filter)
            if m:
                cnpj_filter = m.group(1)
        rows = self.company_repo.db.listar_pendencias_manifestacao(
            cnpj=cnpj_filter,
            status=status_filter if status_filter != "todos" else None,
            limit=500,
        )
        for i in self.pend_tree.get_children():
            self.pend_tree.delete(i)
        for r in rows:
            empresa = r.get("razao_social") or r.get("cnpj_empresa", "")
            self.pend_tree.insert("", "end", iid=f"{r['cnpj_empresa']}|{r['chave_nfe']}", values=(
                empresa,
                r.get("cnpj_empresa", ""),
                r.get("chave_nfe", ""),
                str(r.get("data_emissao", "") or "")[:10],
                r.get("cnpj_emitente", ""),
                r.get("valor_total", ""),
                r.get("nsu", ""),
                r.get("status", ""),
            ))
        # Update empresa combo
        empresas = ["Todas"] + [
            f"{c.get('razao_social', c['cnpj'])} ({c['cnpj']})"
            for c in self.company_repo.list_companies()
        ]
        self.pend_empresa_combo.configure(values=empresas)

    def _get_selected_pendencias(self) -> list[tuple[str, str]]:
        """Return list of (cnpj_empresa, chave_nfe) for selected rows."""
        result = []
        for iid in self.pend_tree.selection():
            parts = iid.split("|", 1)
            if len(parts) == 2:
                result.append((parts[0], parts[1]))
        return result

    def _manifestar_selecionadas(self):
        selected = self._get_selected_pendencias()
        if not selected:
            from tkinter import messagebox as _mb
            _mb.showwarning("Pendências", "Selecione ao menos uma pendência.")
            return
        self.tabs.set("Logs")
        self.log_text.insert("end", f"\n==== MANIFESTAR {len(selected)} SELECIONADA(S) ====\n")
        thread = threading.Thread(
            target=self._manifestar_thread,
            args=(selected, "210210"),
            daemon=True,
        )
        thread.start()

    def _manifestar_thread(self, selected: list[tuple[str, str]], tipo_evento: str):
        try:
            from services.manifestacao_service import ManifestacaoService
            from repositories.settings_repository import SettingsRepository
            settings = SettingsRepository().load()
            download_dir = Path(settings.download_dir or "downloads")
            db_path = Path("database/nfe_downloader.db")
            svc = ManifestacaoService(download_dir, db_path, homologacao=settings.homologacao)

            # Group by company
            by_cnpj: dict[str, list[str]] = {}
            for cnpj, chave in selected:
                by_cnpj.setdefault(cnpj, []).append(chave)

            for cnpj, chaves in by_cnpj.items():
                cliente = self.company_repo.get_company(cnpj)
                if not cliente:
                    self.log_queue.put(f"[Manifestação] Empresa {cnpj} não encontrada no banco.\n")
                    continue
                # Temporarily limit pendencias to the selected ones via direct processing
                for chave in chaves:
                    if not svc.db.manifestacao_exists(cnpj, chave, tipo_evento):
                        try:
                            from core.certificate_handler import CertificateHandler
                            from core.manifestacao_destinatario import ManifestacaoDestinatarioClient
                            cert_data = CertificateHandler.load_pfx(
                                cliente["caminho_certificado_pfx"],
                                cliente.get("senha_certificado", ""),
                            )
                            cli = ManifestacaoDestinatarioClient(
                                cert_pem=cert_data.cert_pem,
                                key_pem=cert_data.private_key_pem,
                                homologacao=settings.homologacao,
                            )
                            resp = cli.fazer_manifestacao(cnpj, chave, tipo_evento)
                            cli.cleanup()
                            c_stat = str(resp.get("cStat", ""))
                            x_motivo = str(resp.get("xMotivo", ""))
                            protocolo = str(resp.get("protocolo", "") or "")
                            self.log_queue.put(f"[Manif] {chave} cStat={c_stat} {x_motivo}\n")
                            if c_stat in {"135", "136", "573"}:
                                svc.db.insert_manifestacao(cnpj, chave, tipo_evento, protocolo or None, "registrado")
                                svc.db.atualizar_pendencia_status(cnpj, chave, "manifestado", motivo=f"cStat={c_stat} {x_motivo}", protocolo=protocolo or None)
                            else:
                                svc.db.atualizar_pendencia_status(cnpj, chave, "erro_manifestacao", motivo=f"cStat={c_stat} {x_motivo}")
                        except Exception as exc:
                            self.log_queue.put(f"[Manif] ERRO {chave}: {exc}\n")
                    else:
                        self.log_queue.put(f"[Manif] Já manifestado: {chave}\n")
        except Exception as exc:
            self.log_queue.put(f"[Manifestação] ERRO: {exc}\n")
        self.log_queue.put("==== MANIFESTAÇÃO CONCLUÍDA ====\n")
        self.after(0, self.refresh_pendencias)

    def _reconsultar_selecionadas(self):
        selected = self._get_selected_pendencias()
        if not selected:
            from tkinter import messagebox as _mb
            _mb.showwarning("Pendências", "Selecione ao menos uma pendência.")
            return
        self.tabs.set("Logs")
        self.log_text.insert("end", f"\n==== RECONSULTAR {len(selected)} SELECIONADA(S) ====\n")
        thread = threading.Thread(
            target=self._reconsultar_thread,
            args=(selected,),
            daemon=True,
        )
        thread.start()

    def _reconsultar_thread(self, selected: list[tuple[str, str]]):
        try:
            from services.manifestacao_service import ManifestacaoService
            from repositories.settings_repository import SettingsRepository
            settings = SettingsRepository().load()
            download_dir = Path(settings.download_dir or "downloads")
            db_path = Path("database/nfe_downloader.db")
            svc = ManifestacaoService(download_dir, db_path, homologacao=settings.homologacao)
            for cnpj, chave in selected:
                cliente = self.company_repo.get_company(cnpj)
                if not cliente:
                    self.log_queue.put(f"[Reconsulta] Empresa {cnpj} não encontrada.\n")
                    continue
                result = svc.reconsultar_por_chave(cliente, chave, download_dir)
                if result:
                    self.log_queue.put(f"[Reconsulta] XML obtido: {chave}\n")
                    svc.db.atualizar_pendencia_status(cnpj, chave, "resolvida", motivo="XML completo obtido via reconsulta.")
                else:
                    self.log_queue.put(f"[Reconsulta] XML ainda não disponível: {chave}\n")
        except Exception as exc:
            self.log_queue.put(f"[Reconsulta] ERRO: {exc}\n")
        self.log_queue.put("==== RECONSULTA CONCLUÍDA ====\n")
        self.after(0, self.refresh_pendencias)

    def _processar_tudo_pendencias(self):
        self.tabs.set("Logs")
        self.log_text.insert("end", "\n==== PROCESSAR TUDO: MANIFESTAR + RECONSULTAR ====\n")
        thread = threading.Thread(target=self._processar_tudo_thread, daemon=True)
        thread.start()

    def _processar_tudo_thread(self):
        try:
            from services.manifestacao_service import ManifestacaoService
            from repositories.settings_repository import SettingsRepository
            settings = SettingsRepository().load()
            download_dir = Path(settings.download_dir or "downloads")
            db_path = Path("database/nfe_downloader.db")
            svc = ManifestacaoService(download_dir, db_path, homologacao=settings.homologacao)
            clientes = self.company_repo.list_companies()
            for cliente in clientes:
                cnpj = cliente.get("cnpj", "")
                pendencias = svc.db.count_pendencias_manifestacao(cnpj=cnpj)
                if pendencias == 0:
                    continue
                self.log_queue.put(f"[Manif] Processando {cliente.get('razao_social', cnpj)}: {pendencias} pendência(s)...\n")
                res = svc.processar_pendencias_empresa(
                    cliente,
                    tipo_evento="210210",
                    max_items=50,
                    log_callback=lambda m: self.log_queue.put(m + "\n"),
                )
                self.log_queue.put(
                    f"[Manif] {cliente.get('razao_social', cnpj)}: "
                    f"manifestadas={res['manifestadas']} resolvidas={res['resolvidas']} "
                    f"erros={res['erros']} rejeitadas={res['rejeitadas']}\n"
                )
        except Exception as exc:
            self.log_queue.put(f"[Processar Tudo] ERRO: {exc}\n")
        self.log_queue.put("==== PROCESSAR TUDO CONCLUÍDO ====\n")
        self.after(0, self.refresh_pendencias)
        self.after(0, self.refresh_dashboard)

    def _build_logs(self):
        toolbar = ctk.CTkFrame(self.tab_logs)
        toolbar.pack(fill="x", padx=12, pady=12)
        ctk.CTkButton(toolbar, text="Carregar Log", command=self.load_log_file).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Salvar Log Visível", command=self.save_visible_log).pack(side="left", padx=6, pady=8)
        ctk.CTkButton(toolbar, text="Limpar Tela", command=lambda: self.log_text.delete("1.0", "end")).pack(side="left", padx=6, pady=8)
        self.log_text = ctk.CTkTextbox(self.tab_logs, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.log_text.pack(fill="both", expand=True, padx=18, pady=(0, 16))

    def _build_config(self):
        frame = ctk.CTkScrollableFrame(self.tab_config)
        frame.pack(fill="both", expand=True, padx=18, pady=18)
        self.inputs = {}
        rows = [
            ("Horário diário (HH:MM)", "horario_execucao"),
            ("Pasta de Download", "download_dir"),
            ("Fonte de Saídas: ZIP/Pasta Portal NFeWeb/ERP", "fonte_saidas"),
            ("Data Inicial Manual", "data_inicial"),
            ("Data Final Manual", "data_final"),
            ("Max. Empresas em Paralelo", "max_workers"),
            ("Max. Consultas por Empresa", "max_consultas"),
            ("Pasta de Backup", "backup_dir"),
            ("Dias de Retenção do Backup", "backup_keep_days"),
        ]
        for i, (label, key) in enumerate(rows):
            ctk.CTkLabel(frame, text=label).grid(row=i, column=0, sticky="w", padx=8, pady=8)
            entry = ctk.CTkEntry(frame, width=520)
            entry.grid(row=i, column=1, sticky="ew", padx=8, pady=8)
            self.inputs[key] = entry
            if key in {"download_dir", "fonte_saidas", "backup_dir"}:
                ctk.CTkButton(frame, text="Procurar", width=90, command=lambda k=key: self._browse_folder(k)).grid(row=i, column=2, padx=6)
        ctk.CTkLabel(frame, text="Operação Padrão").grid(row=len(rows), column=0, sticky="w", padx=8, pady=8)
        self.operation_combo = ctk.CTkComboBox(frame, values=["entradas", "saidas", "ambos", "atualizar_todos"], width=220)
        self.operation_combo.grid(row=len(rows), column=1, sticky="w", padx=8, pady=8)

        self.todos_periodos_var = ctk.BooleanVar(value=True)
        self.homologacao_var = ctk.BooleanVar(value=False)
        self.startup_run_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(frame, text="Incremental por NSU / todos os períodos, separando por mês do XML", variable=self.todos_periodos_var).grid(row=len(rows)+1, column=1, sticky="w", padx=8, pady=8)
        ctk.CTkCheckBox(frame, text="Homologação", variable=self.homologacao_var).grid(row=len(rows)+2, column=1, sticky="w", padx=8, pady=8)
        ctk.CTkCheckBox(frame, text="Executar uma vez ao iniciar o serviço", variable=self.startup_run_var).grid(row=len(rows)+3, column=1, sticky="w", padx=8, pady=8)
        ctk.CTkButton(frame, text="Salvar Configurações", width=200, command=self.save_settings).grid(row=len(rows)+4, column=1, sticky="w", padx=8, pady=18)
        frame.grid_columnconfigure(1, weight=1)

    def _build_service_tab(self):
        outer = ctk.CTkScrollableFrame(self.tab_servico)
        outer.pack(fill="both", expand=True, padx=18, pady=18)

        # ── Inicialização automática com o Windows ───────────────────────────
        ctk.CTkLabel(
            outer,
            text="Inicialização Automática com o Windows",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=4, pady=(4, 2))

        text = (
            "Modo recomendado: Windows Service (inicia com o Windows, roda em segundo plano).\n"
            "Alternativa: Task Scheduler executando worker.py --once uma vez por dia.\n\n"
            "Em ambos os casos, o sistema consulta todas as empresas cadastradas 1 vez por dia,\n"
            "no horário definido em Configurações → Horário diário."
        )
        ctk.CTkLabel(outer, text=text, justify="left", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=4, pady=(0, 10))

        btn_row1 = ctk.CTkFrame(outer, fg_color="transparent")
        btn_row1.pack(anchor="w", padx=4, pady=2)
        ctk.CTkButton(btn_row1, text="Instalar Windows Service", width=240, command=lambda: self._run_bat("INSTALAR_SERVICO_WINDOWS.bat")).pack(side="left", padx=4)
        ctk.CTkButton(btn_row1, text="Remover Windows Service", width=240, fg_color="#666666", command=lambda: self._run_bat("REMOVER_SERVICO_WINDOWS.bat")).pack(side="left", padx=4)

        btn_row2 = ctk.CTkFrame(outer, fg_color="transparent")
        btn_row2.pack(anchor="w", padx=4, pady=(4, 2))
        ctk.CTkButton(btn_row2, text="Instalar Task Scheduler", width=240, command=lambda: self._run_bat("INSTALAR_AGENDAMENTO_WINDOWS.bat")).pack(side="left", padx=4)
        ctk.CTkButton(btn_row2, text="Remover Task Scheduler", width=240, fg_color="#666666", command=lambda: self._run_bat("REMOVER_AGENDAMENTO_WINDOWS.bat")).pack(side="left", padx=4)

        # ── Backup automático ────────────────────────────────────────────────
        ctk.CTkLabel(
            outer,
            text="Backup Automático Diário",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=4, pady=(22, 2))

        info_text = (
            "O backup é feito automaticamente uma vez por dia, após a execução diária,\n"
            "usando a SQLite Backup API (consistente mesmo com WAL ativo).\n"
            "Pasta e retenção configuradas em Configurações."
        )
        ctk.CTkLabel(outer, text=info_text, justify="left", font=ctk.CTkFont(size=13)).pack(anchor="w", padx=4, pady=(0, 8))

        self.backup_info_label = ctk.CTkLabel(
            outer,
            text="Último backup: verificando...",
            font=ctk.CTkFont(size=12),
            text_color="#aaaaaa",
        )
        self.backup_info_label.pack(anchor="w", padx=4, pady=(0, 8))

        btn_row3 = ctk.CTkFrame(outer, fg_color="transparent")
        btn_row3.pack(anchor="w", padx=4, pady=2)
        ctk.CTkButton(
            btn_row3,
            text="Fazer Backup Agora",
            width=200,
            fg_color="#1a5e1a",
            command=self._backup_now,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            btn_row3,
            text="Abrir Pasta Backups",
            width=180,
            command=self._open_backup_folder,
        ).pack(side="left", padx=4)

    def _browse_folder(self, key):
        path = filedialog.askdirectory()
        if path:
            self.inputs[key].delete(0, "end")
            self.inputs[key].insert(0, path)

    def _load_settings_to_ui(self):
        s = self.settings_repo.load()
        for key in ["horario_execucao", "download_dir", "fonte_saidas", "data_inicial", "data_final",
                    "max_workers", "max_consultas", "backup_dir", "backup_keep_days"]:
            self.inputs[key].delete(0, "end")
            self.inputs[key].insert(0, str(getattr(s, key, "")))
        self.operation_combo.set(s.operacao_padrao)
        self.todos_periodos_var.set(s.todos_periodos)
        self.homologacao_var.set(s.homologacao)
        self.startup_run_var.set(s.executar_ao_iniciar_servico)

    def save_settings(self):
        try:
            s = AppSettings(
                horario_execucao=self.inputs["horario_execucao"].get().strip() or "02:00",
                operacao_padrao=self.operation_combo.get() or "ambos",
                homologacao=bool(self.homologacao_var.get()),
                todos_periodos=bool(self.todos_periodos_var.get()),
                data_inicial=self.inputs["data_inicial"].get().strip(),
                data_final=self.inputs["data_final"].get().strip(),
                download_dir=self.inputs["download_dir"].get().strip() or "downloads",
                fonte_saidas=self.inputs["fonte_saidas"].get().strip(),
                max_workers=int(self.inputs["max_workers"].get() or 3),
                max_consultas=int(self.inputs["max_consultas"].get() or 200),
                executar_ao_iniciar_servico=bool(self.startup_run_var.get()),
                backup_dir=self.inputs["backup_dir"].get().strip() or "backups",
                backup_keep_days=int(self.inputs["backup_keep_days"].get() or 30),
            )
            self.settings_repo.save(s)
            messagebox.showinfo("Configurações", "Configurações salvas com sucesso.")
        except Exception as exc:
            messagebox.showerror("Erro", str(exc))

    def refresh_all(self):
        self.refresh_dashboard()
        self.refresh_companies()
        self.refresh_pendencias()
        self.refresh_backup_info()
        self.load_log_file(tail=250)

    def refresh_backup_info(self):
        try:
            from services.backup_service import BackupService
            from pathlib import Path as _Path
            s = self.settings_repo.load()
            svc = BackupService(
                _Path("database/nfe_downloader.db"),
                _Path(s.backup_dir or "backups"),
                int(s.backup_keep_days or 30),
            )
            info = svc.info_resumida()
            self.backup_info_label.configure(text=f"Último backup: {info}")
        except Exception:
            pass

    def _backup_now(self):
        """Executa backup imediato em thread de background."""
        import threading as _threading
        self.backup_info_label.configure(text="Realizando backup...")

        def _run():
            try:
                from services.backup_service import BackupService
                from pathlib import Path as _Path
                s = self.settings_repo.load()
                svc = BackupService(
                    _Path("database/nfe_downloader.db"),
                    _Path(s.backup_dir or "backups"),
                    int(s.backup_keep_days or 30),
                )
                path = svc.fazer_backup()
                size_kb = path.stat().st_size / 1024
                self.log_queue.put(f"[Backup] Concluído: {path.name} ({size_kb:.1f} KB)\n")
                self.after(0, self.refresh_backup_info)
                self.after(0, lambda: messagebox.showinfo(
                    "Backup", f"Backup realizado com sucesso:\n{path.name}\n{size_kb:.1f} KB"
                ))
            except Exception as exc:
                self.log_queue.put(f"[Backup] ERRO: {exc}\n")
                self.after(0, lambda: messagebox.showerror("Erro no Backup", str(exc)))
                self.after(0, self.refresh_backup_info)

        _threading.Thread(target=_run, daemon=True).start()

    def _open_backup_folder(self):
        import subprocess as _sp
        s = self.settings_repo.load()
        from pathlib import Path as _Path
        path = _Path(s.backup_dir or "backups").resolve()
        path.mkdir(parents=True, exist_ok=True)
        try:
            _sp.Popen(["explorer", str(path)])
        except Exception as exc:
            messagebox.showerror("Erro", str(exc))

    def refresh_dashboard(self):
        try:
            self.cards["Empresas"].configure(text=str(self.company_repo.count_companies()))
            stats = self.activity_repo.stats_documents()
            entradas = stats.get("entradas_xml_completo", 0)
            saidas = stats.get("saidas_xml_completo", 0)
            bloqueios = self.company_repo.count_bloqueios_sefaz_ativos()
            pendencias = self.company_repo.db.count_pendencias_manifestacao()
            self.cards["Entradas XML"].configure(text=str(entradas))
            self.cards["Saídas XML"].configure(text=str(saidas))
            self.cards["Bloqueios SEFAZ"].configure(text=str(bloqueios))
            self.cards["Pendências Manif."].configure(text=str(pendencias))
            last = self.activity_repo.last_run()
            self.cards["Última Execução"].configure(text=(last["status"] if last else "sem histórico"))
            for i in self.runs_tree.get_children():
                self.runs_tree.delete(i)
            for r in self.activity_repo.list_runs(60):
                self.runs_tree.insert("", "end", values=(r.get("inicio"), r.get("fim"), r.get("origem"), r.get("operacao"), r.get("status"), str(r.get("mensagem") or "")[:120]))
        except Exception:
            pass

    def refresh_companies(self):
        for i in self.company_tree.get_children():
            self.company_tree.delete(i)
        for c in self.company_repo.list_companies():
            nsu = self.company_repo.db.get_ult_nsu(c["cnpj"], "distribuicao")
            bloqueio = self.company_repo.db.get_bloqueio_sefaz_ativo(c["cnpj"])
            bloqueio_txt = ""
            if bloqueio:
                bloqueio_txt = f"até {str(bloqueio.get('bloqueado_ate') or '')[:19]}"
            self.company_tree.insert("", "end", iid=c["cnpj"], values=(c["razao_social"], c["cnpj"], c["uf"], c["caminho_certificado_pfx"], nsu, c.get("data_inicio_historico", "2026-01-01"), c.get("carga_inicial_status", ""), bloqueio_txt))

    def import_excel(self):
        path = filedialog.askopenfilename(title="Importar empresas", filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        try:
            res = self.company_repo.import_excel(Path(path))
            msg = f"Importadas com sucesso: {res.sucesso}"
            if res.falhas:
                msg += "\n\nFalhas:\n" + "\n".join(res.falhas[:30])
            messagebox.showinfo("Importação concluída", msg)
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("Erro ao importar", str(exc))

    def add_company(self):
        CompanyDialog(self, self.company_repo, on_saved=self.refresh_all)

    def _selected_company(self):
        sel = self.company_tree.selection()
        if not sel:
            messagebox.showwarning("Empresas", "Selecione uma empresa.")
            return None
        return self.company_repo.get_company(sel[0])

    def edit_company(self):
        company = self._selected_company()
        if company:
            CompanyDialog(self, self.company_repo, company=company, on_saved=self.refresh_all)

    def delete_company(self):
        company = self._selected_company()
        if not company:
            return
        if messagebox.askyesno("Excluir", f"Excluir {company['razao_social']}?"):
            self.company_repo.delete_company(company["cnpj"])
            self.refresh_all()

    def run_selected_company(self):
        company = self._selected_company()
        if not company or self.running:
            return
        self.save_settings()
        self.running = True
        self.run_button.configure(state="disabled", text="Executando...")
        self.status_label.configure(text=f"Status: executando {company['cnpj']}")
        self.tabs.set("Logs")
        self.log_text.insert("end", f"\n==== EXECUÇÃO MANUAL EMPRESA INICIADA: {company['razao_social']} | {company['cnpj']} ====\n")
        thread = threading.Thread(target=self._run_company_thread, args=(company["cnpj"], False), daemon=True)
        thread.start()

    def run_initial_load_selected(self):
        company = self._selected_company()
        if not company or self.running:
            return
        if not messagebox.askyesno("Carga Inicial", f"Sincronizar histórico desde {company.get('data_inicio_historico', '2026-01-01')} para {company['razao_social']}?\n\nA operação usa NSU incremental e salva somente XML completo 55/65."):
            return
        self.company_repo.marcar_carga_inicial_pendente(company["cnpj"], company.get("data_inicio_historico", "2026-01-01"))
        self.save_settings()
        self.running = True
        self.run_button.configure(state="disabled", text="Executando...")
        self.status_label.configure(text=f"Status: carga inicial {company['cnpj']}")
        self.tabs.set("Logs")
        self.log_text.insert("end", f"\n==== CARGA INICIAL EMPRESA INICIADA: {company['razao_social']} | {company['cnpj']} ====\n")
        thread = threading.Thread(target=self._run_company_thread, args=(company["cnpj"], True), daemon=True)
        thread.start()

    def _run_company_thread(self, cnpj: str, carga_inicial: bool):
        ok = self.execution_service.run_company(cnpj, origem="gui", carga_inicial=carga_inicial, log_callback=lambda m: self.log_queue.put(m))
        self.log_queue.put("\n==== EXECUÇÃO EMPRESA FINALIZADA: " + ("SUCESSO" if ok else "ERRO") + " ====\n")
        self.running = False

    def run_now(self):
        if self.running:
            return
        self.save_settings()
        self.running = True
        self.run_button.configure(state="disabled", text="Executando...")
        self.status_label.configure(text="Status: executando")
        self.tabs.set("Logs")
        self.log_text.insert("end", "\n==== EXECUÇÃO MANUAL INICIADA ====\n")
        thread = threading.Thread(target=self._run_now_thread, daemon=True)
        thread.start()

    def _run_now_thread(self):
        ok = self.execution_service.run_once(origem="gui", log_callback=lambda m: self.log_queue.put(m))
        self.log_queue.put("\n==== EXECUÇÃO FINALIZADA: " + ("SUCESSO" if ok else "ERRO") + " ====\n")
        self.running = False

    def _poll_logs(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log_text.insert("end", msg)
                self.log_text.see("end")
        except queue.Empty:
            pass
        if not self.running:
            self.run_button.configure(state="normal", text="Executar Agora")
            self.status_label.configure(text="Status: pronto")
        self.after(350, self._poll_logs)

    def _auto_refresh(self):
        self.refresh_dashboard()
        self.after(5000, self._auto_refresh)

    def load_log_file(self, tail: int = 600):
        paths = [Path("logs/nfe_downloader.log"), Path("logs/worker.log")]
        lines: list[str] = []
        for p in paths:
            if p.exists():
                content = p.read_text(encoding="utf-8", errors="ignore").splitlines()
                lines.append(f"===== {p} =====")
                lines.extend(content[-tail:])
        if lines:
            self.log_text.delete("1.0", "end")
            self.log_text.insert("end", "\n".join(lines) + "\n")

    def save_visible_log(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Texto", "*.txt")])
        if path:
            Path(path).write_text(self.log_text.get("1.0", "end"), encoding="utf-8")
            messagebox.showinfo("Log", "Log salvo.")

    def open_downloads(self):
        path = Path(self.inputs["download_dir"].get() or "downloads").resolve()
        path.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["explorer", str(path)])
        except Exception as exc:
            messagebox.showerror("Erro", str(exc))

    def _run_bat(self, bat_name: str):
        bat = Path(bat_name)
        if not bat.exists():
            messagebox.showerror("Arquivo não encontrado", str(bat.resolve()))
            return
        subprocess.Popen(["cmd", "/c", "start", "", str(bat.resolve())], shell=False)


if __name__ == "__main__":
    app = NFeDownloaderGUI()
    app.mainloop()
