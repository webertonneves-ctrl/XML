# NF-e Downloader V8.2 PRO

Versão com bloqueio SEFAZ inteligente: quando a SEFAZ retornar cStat 656, o sistema salva o ultNSU, registra bloqueio local por 65 minutos, pula automaticamente a empresa bloqueada nas próximas execuções e continua processando as demais empresas.

Também mantém a regra V8/V8.1: salvar somente XML completo de NF-e/NFC-e modelos 55 e 65; resumos e eventos não são salvos como XML contábil.

---

# V7.2 Desktop PRO - Competência fiscal por chave

Esta versao corrige os arquivos .bat para Windows CMD usando CRLF, evitando erros como: ho, ause, rrorlevel, xit.

# NF-e Downloader V7.2 PRO

Versão desktop profissional com GUI, execução incremental por NSU, agendamento diário e suporte a Windows Service/Task Scheduler.

## Principais recursos

- Mantém a lógica funcional da V6.3:
  - entradas via Distribuição DF-e por NSU;
  - saídas completas por fonte externa de XMLs do ERP/emissor;
  - classificação real por `emit/CNPJ` e `dest/CNPJ`;
  - deduplicação `resNFe` x `procNFe`;
  - eventos separados entre entrada e saída;
  - proteção contra `cStat 656` sem retry indevido;
  - pastas sempre por mês real do XML.
- Interface gráfica moderna com CustomTkinter.
- Cadastro de empresas por Excel e manual.
- Execução manual pelo botão **Executar Agora**.
- Agendamento diário.
- Inicialização automática com Windows via Service ou Task Scheduler.
- SQLite como persistência local.

## Instalação

1. Extraia o ZIP em uma pasta fixa, por exemplo:

```txt
C:\Users\Weberton Filho\OneDrive\Documentos\PROJETO\sistema_v7
```

2. Rode:

```bat
INSTALAR_E_TESTAR.bat
```

3. Abra:

```bat
ABRIR_SISTEMA.bat
```

## Uso recomendado

1. Abra a interface.
2. Vá em **Empresas**.
3. Importe a planilha Excel ou cadastre manualmente.
4. Vá em **Configurações**:
   - horário diário;
   - operação padrão;
   - pasta de download;
   - fonte externa de saídas, se houver;
   - marcar `Incremental por NSU / todos os períodos` para rotina diária.
5. Clique em **Executar Agora** para testar.
6. Depois instale o **Windows Service** ou o **Task Scheduler**.

## Planilha de empresas

Colunas obrigatórias:

```txt
Razao_Social
CNPJ
Caminho_Certificado_PFX
Senha_Certificado
UF
```

## Arquitetura

```txt
core/                  lógica fiscal, XML, certificados, SEFAZ
models/                modelos de dados
repositories/          persistência SQLite e configurações
services/              execução e agendamento
ui/                    pacote reservado para UI
app_gui.py             interface gráfica principal
worker.py              execução única ou loop agendado
windows_service.py     serviço do Windows com pywin32
main.py                CLI preservada da V6.3, compatível com automações antigas
```

## Agendamento

### Opção 1 - Windows Service, recomendado

Execute como administrador:

```bat
INSTALAR_SERVICO_WINDOWS.bat
```

O serviço instalado é:

```txt
NFeDownloaderV7
```

Ele sobe com o Windows e consulta o horário salvo na tela de configurações.

### Opção 2 - Task Scheduler

Execute:

```bat
INSTALAR_AGENDAMENTO_WINDOWS.bat
```

Ele cria uma tarefa diária chamada:

```txt
NFeDownloaderV7
```

## Incremental

O incremental é baseado no `ultNSU` armazenado em SQLite na tabela `controle_nsu`.

A cada execução:

1. O sistema lê o último NSU de cada empresa.
2. Consulta somente os próximos documentos disponíveis.
3. Atualiza o NSU final retornado pela SEFAZ.
4. Salva cada XML na pasta do mês real do documento.

## Saídas

A Distribuição DF-e não deve ser usada como fonte principal de XML completo emitido pela própria empresa.

A V7 mantém o módulo correto:

```txt
Saídas = fonte externa do ERP/emissor/backup/portal
```

Configure a pasta em **Configurações > Fonte Externa de Saídas**.

## Pastas de resultado

```txt
downloads\EMPRESA_CNPJ\MM-AAAA\entradas_xml_completo
downloads\EMPRESA_CNPJ\MM-AAAA\saidas_xml_completo
downloads\EMPRESA_CNPJ\MM-AAAA\eventos_entrada
downloads\EMPRESA_CNPJ\MM-AAAA\eventos_saida
reports\relatorio_execucao.xlsx
logs\nfe_downloader.log
logs\worker.log
```

## Observação crítica

Não rode a rotina de Distribuição DF-e reiniciando NSU do zero. Isso gera risco de `cStat 656 - Consumo Indevido`.

Use sempre o banco SQLite preservado:

```txt
database\nfe_downloader.db
```


## Correção V7.2 - eventos e competência fiscal

Eventos (`procEventoNFe`/`resEvento`) agora são filtrados e salvos pela competência da NF-e original extraída da chave de acesso (`AAMM`), e não pela data do evento. Exemplo: chave `522505...` pertence a 05/2025, mesmo se o evento ocorreu em 04/2026. Isso evita misturar eventos de notas antigas dentro do mês corrente.

Incluído `AUDITAR_PASTA_XML.bat` para gerar relatório XLSX com tipo XML, classificação, CNPJ emitente/destinatário, data do XML e competência contábil.

## V7.3 - Saídas completas por Portal/ERP

A Distribuição DFe é mantida como fonte principal para ENTRADAS e eventos de interesse. Para SAÍDAS completas (`saidas_xml_completo`), a fonte correta deve ser externa: ZIP/pasta/XML baixado do Portal NFeWeb/SEFAZ, ERP, emissor próprio ou backup do cliente.

### Importar saídas do Portal NFeWeb/SEFAZ GO

1. No portal oficial, faça a consulta das notas emitidas do período.
2. Use o botão de baixar todos os arquivos ou baixe os XMLs de Autorização/Evento.
3. Rode `IMPORTAR_SAIDAS_PORTAL_GO.bat`.
4. Informe o ZIP, pasta ou XML baixado do portal.

O sistema vai separar:

- `saidas_xml_completo`: XML completo de autorização da NF-e emitida pela empresa (`procNFe`/`NFe`).
- `eventos_saida`: XML de evento da nota emitida pela empresa (`procEventoNFe`, `resEvento`, cancelamento etc.).

### Observação fiscal/técnica

Evento de saída não é XML completo de saída. Uma mesma NF-e pode gerar o XML de autorização e um ou mais eventos. Por isso a contagem de arquivos pode ser maior que a quantidade de notas exibidas no portal.
