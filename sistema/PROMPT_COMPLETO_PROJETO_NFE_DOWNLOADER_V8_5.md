# PROMPT COMPLETO — PROJETO NF-e Downloader / Captura Fiscal XML 55/65

Você é um desenvolvedor sênior especialista em sistemas fiscais brasileiros, NF-e/NFC-e, integração com SEFAZ, certificado digital A1, XML fiscal, automação contábil, Python desktop e arquitetura de sistemas robustos para escritórios contábeis. Continue o desenvolvimento do projeto abaixo preservando tudo que já funciona e corrigindo as lacunas técnicas restantes.

## 1. Objetivo central do projeto

Desenvolver e manter um sistema desktop em Python para escritório contábil, voltado à captura, importação, classificação, armazenamento e auditoria de XMLs fiscais de empresas clientes.

O objetivo operacional é simples e rígido:

- Baixar/importar somente XML completo de notas fiscais úteis ao fechamento contábil.
- Trabalhar com NF-e modelo 55 e NFC-e modelo 65.
- Separar compras/entradas e vendas/saídas.
- Não salvar nas pastas finais: resumos, eventos, cancelamentos isolados, procEventoNFe, resEvento, resNFe, XML técnico, documentos fora de modelo 55/65 ou arquivos que não sejam nota fiscal completa.
- Separar por empresa, competência e tipo.
- Preservar histórico incremental por NSU para evitar consumo indevido.
- Permitir operação com aproximadamente 150+ empresas.

Estrutura final desejada de downloads:

```txt
downloads/
└── EMPRESA_CNPJ/
    └── MM-AAAA/
        ├── compras_modelo_55/
        ├── compras_modelo_65/
        ├── vendas_modelo_55/
        └── vendas_modelo_65/
```

Canceladas não devem ficar nas pastas finais. Quando detectadas, mover para área separada de controle interno, por exemplo:

```txt
downloads/_canceladas_ignoradas/
```

## 2. Contexto do usuário e operação real

O usuário é contador e pretende usar o sistema para baixar XMLs de várias empresas clientes, por competência. Exemplo:

- Em 02/05/2026, baixar XMLs de 01/04/2026 a 30/04/2026.
- Em 01/06/2026, baixar XMLs de 01/05/2026 a 31/05/2026.
- Para empresa nova, regra definida: executar carga inicial a partir de 01/01/2026 até o mais recente disponível.

A operação contábil exige confiabilidade superior a simples volume de arquivos. É melhor retornar zero XML útil do que salvar resumo/evento como se fosse nota.

## 3. Tecnologias atuais

Projeto atual: `V8.5 LOOP NSU 137 PARCIAL + VENDAS 55/65 + CANCELADAS - 2026-05-06`.

Stack atual:

- Python 3.11.
- Interface desktop com `customtkinter`.
- SQLite local.
- Certificado digital A1 `.pfx`.
- Bibliotecas principais:
  - `requests`
  - `cryptography`
  - `pandas`
  - `openpyxl`
  - `lxml`
  - `xmltodict`
  - `defusedxml`
  - `loguru`
  - `tqdm`
  - `PyYAML`
  - `customtkinter`
  - `pywin32` no Windows.

Arquivos/pastas importantes da versão atual:

```txt
main.py
app_gui.py
worker.py
windows_service.py
requirements.txt
config/app_settings.json
config/config.yaml
core/certificate_handler.py
core/nfe_distribuicao_dfe.py
core/xml_classifier.py
core/saida_importer.py
core/manifestacao_destinatario.py
core/nfe_consulta_emitente.py
database/db_handler.py
models/cliente.py
repositories/company_repository.py
repositories/settings_repository.py
repositories/activity_repository.py
services/execution_service.py
services/scheduler_engine.py
tools/ajustar_nsu_manual.py
tools/auditar_xml_pasta.py
tools/gerenciar_bloqueios_sefaz.py
tools/limpar_resumos_eventos.py
tools/reorganizar_downloads_por_mes.py
tools/reprocessar_canceladas_downloads.py
tools/zerar_nsu.py
```

Scripts `.bat` importantes:

```txt
INSTALAR_E_TESTAR.bat
ABRIR_SISTEMA.bat
EXECUTAR_SISTEMA.bat
EXECUTAR_EMPRESA_ESPECIFICA.bat
EXECUTAR_CARGA_INICIAL_EMPRESA.bat
IMPORTAR_VENDAS_55_65.bat
IMPORTAR_XMLS_COMPLETOS_PORTAL_ERP.bat
IMPORTAR_SAIDAS_PORTAL_GO.bat
GERENCIAR_BLOQUEIOS_SEFAZ.bat
REPROCESSAR_CANCELADAS_DOWNLOADS.bat
LIMPAR_RESUMOS_EVENTOS_DOWNLOADS.bat
AUDITAR_PASTA_XML.bat
ZERAR_NSU.bat
AJUSTAR_NSU_MANUAL.bat
REORGANIZAR_DOWNLOADS_POR_MES.bat
INICIAR_WORKER_LOOP.bat
INSTALAR_SERVICO_WINDOWS.bat
INSTALAR_AGENDAMENTO_WINDOWS.bat
VALIDAR_VERSAO.bat
```

## 4. Base técnica oficial que deve guiar o sistema

### 4.1 NFeDistribuicaoDFe

O WebService `NFeDistribuicaoDFe` permite que um ator da NF-e acesse documentos fiscais eletrônicos e informações resumidas que sejam de seu interesse e que não tenham sido gerados por ele. Isso significa que ele é adequado principalmente para capturar documentos destinados ao CNPJ, como compras/entradas, mas não deve ser tratado como fonte confiável para vendas emitidas pela própria empresa.

Endpoint usado em produção no Ambiente Nacional:

```txt
https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx
```

### 4.2 NSU

A consulta por `distNSU` trabalha com `ultNSU` e `maxNSU`.

Regra obrigatória:

```txt
- Sempre usar o ultNSU retornado pela consulta anterior.
- O ultNSU é o ponto a partir do qual a leitura deve continuar.
- Quando ultNSU == maxNSU, não existem mais documentos a recuperar naquele momento.
```

### 4.3 cStat relevante

Principais códigos tratados:

```txt
138 = Documento(s) localizado(s). Processar lote, salvar controles e continuar enquanto ultNSU < maxNSU.
137 = Nenhum documento localizado. Só encerrar se ultNSU == maxNSU. Se ultNSU < maxNSU, continuar loop.
656 = Consumo indevido. Salvar ultNSU retornado, bloquear empresa localmente por 65 minutos e não consultar novamente até vencer.
```

Importante: houve caso real em que a SEFAZ retornou:

```txt
cStat=137
ultNSU=000000000000050
maxNSU=000000000002523
```

O sistema antigo parava indevidamente no primeiro 137. A V8.5 corrige isso: `137` com `ultNSU < maxNSU` é lote vazio parcial, não fim de varredura.

### 4.4 Limite histórico

A Distribuição DF-e não deve ser prometida como “todo histórico desde abertura da empresa”. A regra prática é buscar o histórico disponível no Ambiente Nacional. Para empresa nova, o sistema deve fazer carga inicial desde 01/01/2026 como regra interna, mas pode não conseguir tudo se o Ambiente Nacional não disponibilizar documentos antigos.

### 4.5 Tipos de retorno do DFe

A SEFAZ pode retornar lotes com `docZip` de diferentes schemas:

```txt
procNFe_v4.00.xsd       = XML completo de NF-e autorizada/processada.
resNFe_v1.01.xsd        = resumo da NF-e, não serve como XML contábil final.
procEventoNFe           = evento processado, não é nota.
resEvento               = resumo de evento, não é nota.
```

Regra do projeto:

```txt
Salvar em downloads finais somente procNFe/NFe completo modelo 55/65.
Não salvar resNFe/resEvento/procEventoNFe nas pastas finais.
Registrar resNFe como pendência de manifestação.
Usar eventos apenas para controle, especialmente cancelamento.
```

### 4.6 Manifestação do destinatário

Quando a Distribuição DF-e retorna apenas `resNFe`, a nota de compra pode estar pendente de manifestação. O sistema deve armazenar a chave na tabela de pendências e futuramente executar manifestação do destinatário.

Eventos relevantes:

```txt
210200 = Confirmação da Operação.
210210 = Ciência da Operação.
210220 = Desconhecimento da Operação.
210240 = Operação não Realizada.
```

Recomendação padrão do projeto:

```txt
Usar Ciência da Operação 210210 para tentar obter XML completo posteriormente, mas somente com configuração/autorização explícita do usuário.
Não usar Confirmação da Operação automaticamente sem decisão fiscal do contador.
```

### 4.7 Cancelamento

O `procNFe` de autorização normalmente mostra:

```txt
protNFe/infProt/cStat = 100
xMotivo = Autorizado o uso da NF-e
```

Esse XML não carrega, sozinho, informação posterior de cancelamento. Cancelamento de NF-e é evento separado, normalmente:

```txt
tpEvento = 110111
```

Regra do sistema:

```txt
- Detectar eventos de cancelamento por chave.
- Registrar chave em notas_canceladas.
- Se a nota autorizada já estiver em compras_modelo_55/65 ou vendas_modelo_55/65, movê-la para _canceladas_ignoradas.
- Se o evento vier antes da autorização, impedir salvar a autorização depois nas pastas finais.
```

## 5. Evolução do projeto até aqui

### V3/V4 — SOAP direto e diagnóstico inicial SEFAZ

- Implementada chamada direta ao WebService de Distribuição DF-e.
- Houve erro `cStat 215 - Falha no esquema XML`.
- Diagnóstico: `cUFAutor` estava incorreto/fixo como `91`.
- Correção posterior: mapear UF da empresa para código correto da UF.

Exemplos:

```txt
GO = 52
SP = 35
MG = 31
AL = 27
DF = 53
```

### V5 — Período + cUFAutor + loop NSU

- Implementado período mensal fechado.
- Se rodar em 02/05/2026, padrão: 01/04/2026 a 30/04/2026.
- Se rodar em 01/06/2026, padrão: 01/05/2026 a 31/05/2026.
- Implementada consulta incremental por NSU.
- Correção de `cUFAutor` por UF.
- Classificação inicial de documentos.

### V6 — Classificação real, deduplicação e fonte externa de saídas

Implementações:

- Classificação real por `emit/CNPJ` e `dest/CNPJ`.
- Deduplicação entre `resNFe` e `procNFe`.
- Eventos separados de entrada e saída.
- Relatório separando “XML completo de saída” de “evento de saída”.
- Módulo próprio para saídas por fonte externa.

Conclusão técnica alcançada: Distribuição DF-e baixava bem entradas, mas não entregava vendas completas.

### V6.2 — Pastas por mês real do XML

- Corrigido problema em que tudo ia para `TODOS_PERIODOS`.
- XML passou a ser salvo pela competência real do documento.
- Para eventos, competência passou a considerar a chave da NF-e, não apenas a data do evento.

### V6.3 — Anticonsumo indevido

- Tratamento inicial de `cStat=656`.
- Sistema passou a parar em consumo indevido e salvar o `ultNSU` retornado.
- Evitou retry burro.

### V7 — Desktop PRO

- Interface gráfica com `customtkinter`.
- Dashboard.
- Cadastro de empresas.
- Importação por Excel.
- Execução manual.
- Execução automática via worker.
- Scripts de serviço Windows e Task Scheduler.
- Histórico/logs.

### V7.1 — Correção dos BATs

- Corrigido problema de quebra de linha Linux LF em `.bat`.
- Padronização para CRLF Windows.

### V7.5 — Empresa isolada

- Adicionado botão/rotina para executar apenas uma empresa.
- Essencial para diagnóstico, testes e evitar consumo indevido em lote.

### V8 — Somente notas fiscais 55/65

Mudança conceitual fundamental:

- Sistema deixou de salvar `resNFe`, `resEvento`, `procEventoNFe` em downloads finais.
- Regra final: somente XML completo modelo 55/65.

### V8.1 — Carga inicial desde 01/01/2026

- Empresas novas entram com carga inicial pendente.
- Campo `data_inicio_historico` padrão `2026-01-01`.
- Carga inicial consulta desde `ultNSU=0` até o `maxNSU` disponível.
- Salva somente XML completo 55/65.
- Registra resumos em `pendencias_manifestacao`.

### V8.2 — Bloqueio inteligente SEFAZ / cStat 656

- Criada tabela `controle_bloqueios_sefaz`.
- Se a SEFAZ retorna `656`, o sistema:
  - salva ultNSU;
  - registra bloqueio por 65 minutos;
  - pula aquela empresa até o prazo vencer;
  - continua outras empresas.
- Criado script `GERENCIAR_BLOQUEIOS_SEFAZ.bat`.

### V8.3 — Tratamento de canceladas

- Criada tabela `notas_canceladas`.
- Detecta evento `tpEvento=110111`.
- Move nota cancelada para `_canceladas_ignoradas`.
- Impede salvar nota autorizada se a chave já consta como cancelada.
- Mantém pastas finais limpas.

### V8.4 — Vendas/Saídas 55/65 por fonte externa

- Implementado importador de vendas 55/65 por fonte externa:
  - ZIP;
  - pasta;
  - XML avulso;
  - Portal SEFAZ/NFeWeb;
  - ERP;
  - emissor.
- Criado script `IMPORTAR_VENDAS_55_65.bat`.
- Regra: só salva vendas se `emit/CNPJ` for o CNPJ da empresa e modelo for 55 ou 65.
- Vendas não devem ser esperadas pela Distribuição DF-e.

### V8.5 — Loop NSU corrigido para 137 parcial

- Corrigido caso em que `cStat=137` vinha com `ultNSU < maxNSU`.
- Agora o sistema continua consultando até `ultNSU == maxNSU`.
- Regra final:

```txt
cStat 138: processa docs e continua se ultNSU < maxNSU.
cStat 137 + ultNSU < maxNSU: continua.
cStat 137 + ultNSU == maxNSU: encerra.
cStat 656: bloqueia localmente 65 minutos.
```

## 6. Estado atual funcional

O sistema atual já faz:

- Cadastro de empresas manual.
- Importação de empresas por Excel.
- Execução por lote.
- Execução de empresa isolada.
- Carga inicial desde 01/01/2026 para empresa nova.
- Consulta Distribuição DF-e por NSU.
- Controle incremental por `controle_nsu`.
- Tratamento de `cStat 656` com bloqueio local.
- Tratamento correto de `137` parcial.
- Salvamento apenas de XML completo 55/65.
- Ignora resumos/eventos nas pastas finais.
- Registra pendências de manifestação.
- Trata canceladas por evento.
- Importa vendas 55/65 por fonte externa.
- Organiza pastas por empresa, mês e tipo.
- Gera relatório Excel de execução.
- Possui interface desktop e scripts `.bat`.

## 7. Banco de dados atual — SQLite

Tabelas principais em `database/db_handler.py`:

```txt
clientes
controle_nsu
controle_bloqueios_sefaz
documentos
manifestacoes
pendencias_manifestacao
notas_canceladas
log_execucao
```

### clientes

Campos relevantes:

```txt
cnpj
razao_social
caminho_certificado_pfx
senha_certificado
senha_hash
uf
created_at
data_inicio_historico
carga_inicial_status
carga_inicial_inicio
carga_inicial_fim
```

### controle_nsu

```txt
cnpj
tipo
ult_nsu
updated_at
```

### documentos

Registra tudo processado, inclusive itens ignorados, pendências e salvos:

```txt
cnpj_cliente
chave
nsu
schema
tipo_xml
classificacao
origem
data_documento
emit_cnpj
dest_cnpj
chave_emit_cnpj
modelo
serie
numero
valor_total
evento_tipo
evento_seq
caminho_arquivo
status
justificativa
created_at
```

### pendencias_manifestacao

Usada para `resNFe` que não é XML completo:

```txt
cnpj_empresa
chave_nfe
modelo
data_emissao
cnpj_emitente
cnpj_destinatario
valor_total
origem
status
nsu
motivo
criado_em
atualizado_em
```

### notas_canceladas

```txt
cnpj_empresa
chave_nfe
modelo
data_evento
evento_tipo
evento_seq
evento_cstat
evento_motivo
nsu
origem
criado_em
atualizado_em
```

### controle_bloqueios_sefaz

```txt
cnpj
cstat
motivo
ult_nsu
max_nsu
bloqueado_ate
ativo
criado_em
atualizado_em
```

## 8. Regras de classificação XML

A classificação deve ser feita lendo o conteúdo real do XML, não pelo nome do arquivo.

### Compra/entrada

```txt
modelo in {55, 65}
dest/CNPJ == CNPJ da empresa
XML é completo: procNFe ou NFe com protocolo/autorização
não está cancelado
```

Destino:

```txt
compras_modelo_55 ou compras_modelo_65
```

### Venda/saída

```txt
modelo in {55, 65}
emit/CNPJ == CNPJ da empresa
XML é completo
não está cancelado
origem externa: portal/ERP/emissor/ZIP/pasta/XML
```

Destino:

```txt
vendas_modelo_55 ou vendas_modelo_65
```

### Resumo

```txt
schema = resNFe_v1.01.xsd
```

Ação:

```txt
não salvar em downloads finais
registrar em pendencias_manifestacao
```

### Evento

```txt
schema = procEventoNFe ou resEvento
```

Ação:

```txt
não salvar em downloads finais
se tpEvento=110111, registrar cancelamento
se outro evento, apenas registrar/ignorar conforme regra
```

## 9. Pontos críticos descobertos em testes reais

### 9.1 Distribuição DF-e retorna compras, não vendas completas

Em testes de empresas reais, a Distribuição DF-e retornou entradas completas, resumos e eventos, mas não vendas completas. Isso não deve ser tratado como erro de classificação.

Conclusão:

```txt
Compras = Distribuição DF-e + manifestação quando necessário.
Vendas = fonte externa / portal / ERP / emissor / RPA.
```

### 9.2 Entradas faltantes são resumos pendentes

Em um teste real, de 331 documentos retornados, foram observados:

```txt
procNFe completo: 89
resNFe resumo: 95
eventos: 147
```

As entradas “faltantes” tendem a estar nos `resNFe`. Sem manifestação, não há XML completo para salvar.

### 9.3 Canceladas aparecem como procNFe autorizado

Uma nota cancelada pode ter o XML de autorização com `cStat=100`, sem tag de cancelamento dentro do `procNFe`. O cancelamento vem em evento separado `tpEvento=110111`.

Portanto, é obrigatório cruzar eventos por chave.

### 9.4 cStat 137 pode ser parcial

Se `cStat=137` vier com `ultNSU < maxNSU`, continuar consultando. Não encerrar.

### 9.5 cStat 656 não deve gerar retry

Ao receber `656`, salvar bloqueio local e pular empresa. Não tentar novamente antes de 65 minutos.

## 10. O que ainda falta implementar

### 10.1 Módulo de Manifestação do Destinatário

É a próxima grande entrega.

Objetivo:

```txt
Transformar pendências resNFe em XML completo quando possível.
```

Fluxo sugerido:

```txt
1. Listar pendências em pendencias_manifestacao.
2. Permitir configurar manifestação automática por empresa.
3. Padrão recomendado: Ciência da Operação 210210.
4. Enviar evento de manifestação via NFeRecepcaoEvento4.
5. Registrar protocolo/retorno na tabela manifestacoes.
6. Aguardar intervalo configurável.
7. Reconsultar por NSU ou chave.
8. Se vier procNFe, salvar em compras_modelo_55/65.
9. Marcar pendência como resolvida.
10. Se falhar, manter pendente com motivo.
```

Não usar `Confirmação da Operação 210200` automaticamente sem decisão explícita do contador.

### 10.2 Painel de pendências de manifestação

Tela desejada:

```txt
Pendências de Manifestação
- CNPJ empresa
- chave
- data emissão
- emitente
- valor
- NSU
- status
- botão Manifestar
- botão Reconsultar
```

Filtros:

```txt
por empresa
por competência
por emitente
por status
```

### 10.3 RPA ou integração para vendas

Como vendas não vêm pela Distribuição DF-e, faltam fontes automatizadas:

```txt
- RPA Portal NFeWeb/SEFAZ GO
- Integração com ERP/emissor do cliente
- Monitoramento de pasta do cliente
- Importação automática de ZIP/XML
```

A V8.4 já importa vendas por fonte externa. Falta automatizar a obtenção desses arquivos.

### 10.4 Auditoria de completude

Criar relatório comparativo:

```txt
Empresa
Competência
Compras completas 55
Compras completas 65
Vendas completas 55
Vendas completas 65
Pendências manifestação
Canceladas ignoradas
Eventos cancelamento detectados
Último NSU
maxNSU
Status da carga inicial
```

### 10.5 Reprocessamento seguro

Criar rotinas para:

```txt
- reprocessar apenas uma empresa;
- reprocessar uma competência;
- reclassificar XMLs existentes;
- limpar resumos/eventos antigos;
- mover canceladas já salvas;
- rebuild do índice documentos a partir da pasta downloads.
```

### 10.6 Segurança

Melhorar segurança de senhas de certificado:

```txt
- evitar salvar senha em texto puro;
- usar Windows Credential Manager ou criptografia local;
- bloquear visualização direta da senha;
- backup criptografado do banco;
- log sem expor senha/certificado.
```

### 10.7 Robustez operacional

Implementar:

```txt
- fila local por empresa;
- limite de concorrência conservador;
- intervalo entre chamadas;
- controle de falhas por certificado vencido/senha incorreta;
- alerta visual na interface;
- relatório de erro por empresa;
- backup automático do SQLite;
- exportação de logs.
```

## 11. Requisitos não negociáveis

1. Não salvar resumos/eventos nas pastas finais.
2. Não fingir que evento de saída é XML completo de saída.
3. Não tentar obter vendas completas pela Distribuição DF-e como regra principal.
4. Não reiniciar NSU sem comando explícito.
5. Não forçar consulta durante bloqueio 656.
6. Não apagar banco/downloads/configurações durante patches.
7. Preservar compatibilidade com Windows e caminhos com espaço.
8. `.bat` sempre com CRLF e aspas em caminhos.
9. Salvar somente XML completo modelo 55/65.
10. Tratar canceladas por evento `110111`.
11. Manifestação automática deve ser controlada e configurável.

## 12. Comandos e modos atuais

`main.py` suporta argumentos semelhantes a:

```txt
--acao entradas|saidas|ambos|empresa|atualizar_todos
--cnpj CNPJ
--excel caminho.xlsx
--fonte-saidas caminho_para_zip_ou_pasta
--homologacao
--data-inicial DD/MM/AAAA
--data-final DD/MM/AAAA
--todos-periodos
--carga-inicial
--sem-carga-inicial-auto
--data-inicio-historico 01/01/2026
--max-workers 3
--max-consultas 200
--download-dir downloads
--forcar-consulta-bloqueada
```

## 13. Estratégia ideal para próximas versões

### V8.6 — Manifestação do Destinatário

Prioridade máxima.

Entregas:

```txt
- implementar envio de evento 210210 Ciência da Operação;
- tela/lista de pendências;
- botão manifestar selecionadas;
- rotina de reconsulta;
- relatório de pendências resolvidas;
- impedir manifestação duplicada;
- controle de protocolo;
- logs detalhados.
```

### V8.7 — Auditoria de completude e painel fiscal

```txt
- dashboard por competência;
- pendências por empresa;
- canceladas detectadas;
- XMLs úteis por tipo;
- exportação Excel.
```

### V8.8 — Automação/importação avançada de vendas

```txt
- monitorar pasta de vendas por empresa;
- importar automaticamente ZIP/XML de ERP/portal;
- opcionalmente criar RPA de portal específico.
```

### V9 — Server/VPS futuramente

Futuro, não agora.

Ideia:

```txt
FastAPI + PostgreSQL + worker/fila + painel web + backup automático + operação 24/7.
```

Mas a VPS não elimina regras da SEFAZ como 656/limite de 1 hora. Ela apenas automatiza a espera e a fila.

## 14. Como responder e desenvolver

Ao continuar o projeto:

- Seja crítico: não prometa o que a SEFAZ não entrega.
- Priorize confiabilidade fiscal sobre volume de arquivos.
- Sempre separar fonte de compras e fonte de vendas.
- Preservar banco, downloads e configurações em patches.
- Criar patches pequenos quando possível.
- Validar com logs reais.
- Gerar relatório claro para o contador entender o que foi baixado, ignorado, cancelado ou ficou pendente.

## 15. Entregável esperado do próximo desenvolvedor

A próxima entrega ideal é a V8.6 com:

```txt
1. Módulo de Manifestação do Destinatário 210210.
2. Tela/listagem de pendências resNFe.
3. Reconsulta automática após manifestação.
4. Persistência em manifestacoes e pendencias_manifestacao.
5. Download final somente de procNFe modelo 55/65.
6. Relatório de pendências resolvidas/não resolvidas.
7. Zero resumos/eventos nas pastas finais.
```

Mantenha a arquitetura atual e evolua sem quebrar as partes estáveis.
