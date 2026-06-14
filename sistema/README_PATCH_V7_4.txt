PATCH V7.4 - Correção de eventos / DBHandler

Problema corrigido:
AttributeError: 'DBHandler' object has no attribute 'evento_salvo_existe'

Causa:
A atualização anterior preservou a pasta database inteira para não apagar o banco, mas isso também impediu a atualização do arquivo de código database\db_handler.py.

Como aplicar:
1. Extraia este ZIP dentro da pasta raiz do sistema:
   C:\Users\Weberton Filho\OneDrive\Documentos\PROJETO\sistema

2. Execute:
   PATCH_CORRIGIR_EVENTOS_DBHANDLER.bat

3. Confirme se aparece:
   evento_salvo_existe: True

O patch NÃO apaga:
- database\nfe_downloader.db
- downloads
- empresas cadastradas
- configurações
