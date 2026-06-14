V8.3 - Tratamento de notas canceladas

Objetivo:
- Manter nas pastas finais apenas XML completo de compra/venda modelo 55/65.
- Não salvar resumos/eventos.
- Usar eventos de cancelamento apenas como controle para remover/impedir XMLs cancelados.

Regra fiscal implementada:
- O XML nfeProc da NF-e autorizada normalmente permanece com protNFe/cStat=100.
- O cancelamento não aparece dentro do nfeProc original.
- O cancelamento vem como evento separado: procEventoNFe/resEvento com tpEvento=110111.
- Se o evento tiver cStat 135 ou 155, ou se vier resEvento de cancelamento sem cStat explícito, o sistema considera a chave cancelada.

Comportamento:
1. Se o evento de cancelamento chegar antes do XML completo:
   - registra a chave em notas_canceladas;
   - quando o procNFe vier, ignora e não salva nas pastas finais.

2. Se o XML completo já estiver salvo e depois chegar evento de cancelamento:
   - move o XML para downloads\_canceladas_ignoradas;
   - marca o documento no banco como cancelado;
   - remove das pastas finais de compras/vendas.

Nova ferramenta:
- REPROCESSAR_CANCELADAS_DOWNLOADS.bat
  Usa eventos de cancelamento já registrados no banco para mover XMLs cancelados que já estavam salvos antes da V8.3.
