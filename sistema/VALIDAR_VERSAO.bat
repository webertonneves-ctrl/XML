@echo off
cd /d "%~dp0"
chcp 65001 >nul
echo ======================================================
echo VALIDAR VERSAO - NF-e Downloader V7
echo ======================================================
if not exist ".venv\Scripts\python.exe" (
    echo Ambiente .venv nao encontrado. Rode INSTALAR_E_TESTAR.bat.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -c "import inspect, main; from core import nfe_distribuicao_dfe as d; from core.xml_classifier import XmlClassifier; print('APP_VERSION:', main.APP_VERSION); print('DISTRIBUICAO_DFE_VERSION:', d.DISTRIBUICAO_DFE_VERSION); print('Usa requests.post:', 'requests.post' in inspect.getsource(d.NFeDistribuicaoDFeClient.consultar_distribuicao)); print('Tem cUFAutor fixo 91:', '<cUFAutor>91</cUFAutor>' in inspect.getsource(d.NFeDistribuicaoDFeClient._montar_dist_dfe)); print('Tem classificador real:', hasattr(XmlClassifier, 'classificar')); print('UF GO vira:', d.normalizar_uf_codigo('GO')); print('Pastas por mes:', hasattr(main, 'label_mes_documento')); print('Competencia por chave em eventos:', hasattr(main, 'data_competencia_chave_nfe'))"
pause
