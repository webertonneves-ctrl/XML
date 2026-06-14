NF-e Downloader V8.2 - Bloqueio SEFAZ Inteligente

Implementado controle local de cStat 656 - Consumo Indevido.

Regra:
1. Se a SEFAZ retornar 656, o sistema salva o ultNSU retornado.
2. Registra bloqueio local por 65 minutos para aquele CNPJ.
3. Nas próximas execuções, a empresa bloqueada é pulada automaticamente.
4. As demais empresas continuam processando normalmente.
5. Quando o horário vencer, o bloqueio local é limpo automaticamente na próxima checagem.

Novos campos no relatório:
- Bloqueio SEFAZ Ativo
- Bloqueado Ate
- Bloqueio Motivo

Nova ferramenta:
- GERENCIAR_BLOQUEIOS_SEFAZ.bat

Observação: liberar bloqueio local manualmente não libera a trava da SEFAZ. Use apenas se tiver certeza de que o prazo já venceu ou para corrigir registro interno.
