V8.4 - MÓDULO DE SAÍDAS / VENDAS 55 E 65

Objetivo:
- Entradas/compras continuam via Distribuição DF-e, salvando somente XML completo modelo 55/65.
- Saídas/vendas passam a ser importadas por fonte externa: Portal SEFAZ/NFeWeb, ERP, emissor, ZIP, pasta ou XML.

Regras do módulo de vendas:
1. Salva somente XML completo de autorização cujo emit/CNPJ seja empresa cadastrada.
2. Modelos permitidos: 55 e 65.
3. Compras encontradas no ZIP/pasta são ignoradas neste módulo.
4. Resumos e eventos não são salvos nas pastas finais.
5. Eventos de cancelamento tpEvento=110111 são lidos apenas para remover/ignorar notas canceladas.

Pastas finais:
downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_55
downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_65

Como usar:
- Rode IMPORTAR_VENDAS_55_65.bat ou IMPORTAR_SAIDAS_PORTAL_GO.bat
- Informe o ZIP/pasta/XML baixado do portal/ERP/emissor.

Observação técnica:
A Distribuição DF-e não é usada como fonte principal de vendas completas. Para vendas, o XML de autorização precisa vir do portal, ERP, emissor ou backup do cliente.
