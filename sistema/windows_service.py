from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil
except Exception:
    print("pywin32 não instalado. Rode: pip install pywin32")
    raise

from services.scheduler_engine import SchedulerEngine


class NFeDownloaderService(win32serviceutil.ServiceFramework):
    _svc_name_ = "NFeDownloaderV86"
    _svc_display_name_ = "NF-e Downloader V8.6 PRO"
    _svc_description_ = (
        "Executa download incremental diário de XMLs por NSU, "
        "backup automático do banco de dados e importa saídas externas quando configurado."
    )

    def __init__(self, args):
        super().__init__(args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        self.engine: SchedulerEngine | None = None

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        if self.engine:
            self.engine.stop()
        win32event.SetEvent(self.hWaitStop)

    def SvcDoRun(self):
        base_dir = Path(__file__).resolve().parent
        os.chdir(base_dir)
        servicemanager.LogInfoMsg("NF-e Downloader V8.6 Service iniciado")
        self.engine = SchedulerEngine()
        self.engine.loop()
        servicemanager.LogInfoMsg("NF-e Downloader V8.6 Service parado")


if __name__ == "__main__":
    win32serviceutil.HandleCommandLine(NFeDownloaderService)
