# Gravador de Reuniões

Grava o áudio de reuniões e videoaulas no navegador (Google Meet, Teams web, Zoom web, YouTube), transcreve com **Whisper**, separa as vozes com **diarização Community-1 (pyannote)** e gera **notas, resumo e plano de ação** com um LLM — por padrão via **llama.cpp**, com opções de LM Studio, Ollama local/cloud, OpenRouter e um provider separado para jogos, orquestrado pelo OpenWork.

> **Como funciona:** a extensão do Chrome captura o áudio da aba + seu microfone e envia para um servidor local. O processamento (transcrição → diarização → notas) é disparado por você no chat do OpenWork, usando skills e scripts — não é um pipeline automático.

---

## ✨ Funcionalidades

- 🎙️ **Gravação no navegador** — captura o áudio da aba (participantes, vídeo) + seu microfone, mixados em um único arquivo
- 🔊 **Áudio resiliente** — o PCM é processado em um contexto silencioso, separado da reprodução da aba; se a saída física (HDMI/DisplayPort/USB) falhar, a gravação continua e somente a reprodução pode ser perdida
- 🟥 **Painel flutuante de gravação** — exibe o tempo e o botão **Parar** na aba gravada; pode ser arrastado para qualquer posição, reposicionado com as setas e mantém a posição entre gravações e tamanhos de janela
- 📝 **Transcrição** — Whisper (faster-whisper, local) com timestamps
- 👥 **Diarização de vozes** — `pyannote/speaker-diarization-community-1` separa os falantes automaticamente ("Falante 1", "Falante 2"...)
- 📋 **Notas automáticas** — resumo executivo, tópicos, decisões e plano de ação gerados pelo perfil LLM selecionado; inclui lista de participantes derivada da transcrição, com Felipe Armel associado ao rótulo identificado no canal do microfone e `SPEAKER_XX` para vozes não identificadas
- 🗂️ **Material organizado** — áudios, transcrições e notas separados do código, em `99_material/` (ordena no fim do Finder)
- 🧹 **Limpeza automática** — áudios com mais de 5 dias são apagados por padrão (mantendo transcrições e notas; ajuste em `config.yaml`)
- 🔒 **Processamento local por padrão** — provedores cloud (Ollama Cloud e OpenRouter) são opcionais e exigem suas credenciais

---

## 📁 Estrutura do projeto

```
projeto/
├── extension/              ← extensão Chrome (Manifest V3)
│   ├── manifest.json       ← configuração da extensão
│   ├── popup.html/js       ← interface Gravar/Parar
│   ├── background.js       ← service worker (gerencia captura)
│   ├── offscreen.html/js   ← página oculta que captura o áudio
│   ├── toaster-content.js  ← painel flutuante com timer, Parar e alça de movimento
│   ├── toaster-position.js ← posicionamento normalizado e limites do painel
│   ├── toaster-lifecycle.js ← ciclo de vida do painel após recarregar a extensão
│   └── icons/              ← ícones da extensão
├── server/                 ← servidor local de captura (Python/FastAPI)
│   ├── main.py             ← API + WebSocket (127.0.0.1:8765)
│   ├── dashboard.py        ← API e página local de acompanhamento dos jobs
│   └── dashboard/          ← HTML, CSS e JavaScript do painel live
│   ├── audio_store.py      ← salva áudio bruto e mixa em .wav
│   └── requirements.txt   ← dependências do servidor
├── scripts/                ← pipeline de processamento
│   ├── 01_transcrever.py   ← Whisper: áudio → transcrição com timestamps
│   ├── 02_diarizar.py      ← pyannote: áudio → segmentos de fala por voz
│   ├── 03_alinhar.py       ← cruza transcrição + diarização → .md diarizado
│   ├── 04_notas.py         ← LLM configurado: transcrição → resumo + plano de ação
│   ├── 05_limpar.py        ← apaga áudios conforme a retenção configurada
│   ├── 06_pendentes.py     ← lista eventos com áudio mas sem notas (pendentes)
│   ├── 07_processar.py     ← inicia, consulta e retoma jobs locais sob demanda
│   ├── event_deletion.py   ← exclusão segura de uma pasta de evento
│   ├── common.py           ← config + caminhos compartilhados
│   ├── processamento.py    ← estado, locks e execução sequencial do worker
│   ├── alinhar.py          ← lógica de alinhamento (testável)
│   ├── notas.py            ← lógica de notas (testável)
│   ├── limpar.py           ← lógica de limpeza (testável)
│   └── requirements.txt     ← dependências do pipeline
├── .opencode/skills/       ← skills do OpenWork (acionáveis no chat)
│   ├── subir-servidor/     ← "sobe o servidor"
│   ├── processar-gravacao/ ← "processa a gravação de hoje"
│   └── limpar-material/    ← "limpa o material"
├── config.yaml             ← configuração central (modelos, caminhos, retenção)
├── .env.example            ← modelo do .env (token HuggingFace)
├── start.sh                ← sobe o servidor local
└── 99_material/            ← material gerado (separado do código)
    └── YYYY_MM_DD_HH_MM_<nome>/   ← um diretório por gravação (evento)
        ├── audio/
        │   ├── YYYY_MM_DD_HH_MM_<nome>.wav  ← mixado, pronto para processar
        │   └── bruto/      ← gravações brutas (tab + mic separados)
        ├── transcricoes/   ← transcrições diarizadas (.md) + _tmp/
        └── notas/          ← resumos + planos de ação (.md)
```

---

## 📚 Documentação e evolução

- `AGENTS.md` — regras que orientam agentes e validação das mudanças.
- `mapa.md` — inventário detalhado de scripts, skills, ferramentas e fluxos.
- `ROADMAP.md` — histórico permanente da evolução do produto e tarefas futuras.

Ao fazer uma melhoria, corrigir um bug ou trocar uma ferramenta, mantenha os três documentos atualizados conforme a governança descrita em `AGENTS.md`.

---

## 🚀 Instalação (em qualquer computador)

### Pré-requisitos

| Dependência | Onde conseguir | Por quê |
|---|---|---|
| **macOS** (Apple Silicon recomendado) | — | Whisper e pyannote rodam melhor com Metal |
| **Python 3.12** | `brew install python@3.12` | Servidor, host nativo e ambiente virtual |
| **ffmpeg** | `brew install ffmpeg` | Conversão e mixagem de áudio |
| **Chrome** | google.com/chrome | Extensão (Manifest V3) |
| **Servidor de modelo LLM** | llama.cpp, LM Studio, Ollama ou OpenRouter | Geração de notas; o perfil ativo é definido em `config.yaml` |
| **Conta HuggingFace** | huggingface.co | Token para baixar modelos de diarização (grátis) |
| **OpenWork Desktop** (ou OpenCode CLI) | openworklabs.com | Orquestração agêntica: skills, processamento e automações |

> **Sobre o OpenWork/OpenCode:** o pedido de processamento é iniciado pelo **agente**, mas o job local segue independente da chamada do chat via `launchd`. As skills `subir-servidor`, `processar-gravacao` e `limpar-material` vivem em `.opencode/skills/`. A automação de limpeza (08:00) roda apenas com o OpenWork Desktop aberto e conectado; processamento de gravações não usa runner cloud nem agendamento recorrente.

### Passo a passo

```bash
# 1. Clonar o repositório
git clone https://github.com/armel-felipe/gravador-reunioes.git
cd gravador-reunioes

# 2. Instalar os pré-requisitos do sistema
brew install python@3.12 ffmpeg

# 3. Aceitar as condições do modelo e configurar o token HuggingFace
#   https://huggingface.co/pyannote/speaker-diarization-community-1
#   Entre na conta, aceite as condições de acesso do Community-1 e crie
#   um token HuggingFace do tipo Read em https://huggingface.co/settings/tokens
cp .env.example .env
# → edite o .env e troque hf_cole_seu_token_aqui pelo seu token real

# 4. Subir o servidor local
#    Peça "sobe o servidor" no chat ou use o botão "Ligar servidor" da extensão
#    O servidor é iniciado desacoplado via launchd; não rode ./start.sh em primeiro plano.

# 5. Carregar a extensão no Chrome
#    a) Abra chrome://extensions
#    b) Ative o "Modo do desenvolvedor" (canto superior direito)
#    c) Clique em "Carregar sem compactação" (Load unpacked)
#    d) Selecione a pasta extension/ do projeto

# 6. (Opcional) Registrar o controle do servidor pelo popup do Chrome (uma vez)
#    Copie o ID de 32 letras em chrome://extensions e execute:
EXTENSION_ID=<id-da-extensao> ./native_host/install_native_host.sh
#    Depois recarregue a extensão em chrome://extensions.
#    e) Fixe o ícone "Gravador de Reuniões" na barra (quebra-cabeça 🧩 → pin)

# 7. Verificar que está tudo de pé
curl http://127.0.0.1:8765/health
# → {"status":"ok"}
```

Depois da instalação do host, o popup mostra o estado do servidor e oferece **Ligar servidor** e **Desligar servidor**. O desligamento pede confirmação; se houver uma gravação, ela é encerrada e o servidor confirma o salvamento antes de ser parado. O processamento da gravação continua sendo solicitado manualmente no chat.

> **Nota sobre os modelos:** o perfil atualmente ativo em `config.yaml` é `ollama-cloud` (`glm-5.3-flash:cloud`); o modelo padrão do projeto continua sendo o perfil `llama-cpp`. O perfil `games-llama-cpp` permite usar um segundo servidor llama.cpp; o `model` precisa corresponder exatamente ao ID anunciado pelo endpoint `/v1/models`. Cada chamada de geração de notas pode aguardar até 20 minutos por resposta, com 30 segundos para estabelecer a conexão; não há timeout total para o job. Para perfis que exigem autenticação, configure com segurança a variável de ambiente indicada em `api_key_env`.

---

## 🎯 Uso no dia a dia

### 1. Gravar uma reunião/aula

1. Clique em **Ligar servidor** no popup se ele estiver offline
2. Abra a reunião/videoaula no Chrome (Meet, Teams web, Zoom web, YouTube...)
3. Clique no ícone da extensão → digite o **nome** (ex.: `reuniao_orcamento_ana`) → **Gravar**
4. O Chrome pede permissão de **microfone** — aceite (é para capturar sua voz junto)
5. Durante a gravação, use o painel flutuante na aba para acompanhar o tempo ou clicar em **Parar**
6. Para mover o painel, arraste a alça `⠿`; também é possível focá-la e usar as setas (`Shift` + seta move em passos menores)
7. Ao final, clique em **Parar** → "Gravação salva"

O arquivo é salvo como `99_material/2026_09_09_14_30_reuniao_orcamento_ana/audio/2026_09_09_14_30_reuniao_orcamento_ana.wav` (data/hora + nome, agrupado por evento).

O painel começa centralizado no alto da página, permanece dentro dos limites visíveis e salva sua posição normalizada no armazenamento local da extensão. Assim, a posição é restaurada mesmo quando o tamanho da janela muda. Se a extensão for recarregada durante uma gravação, o painel é reinjetado quando necessário; ao parar, ele é removido das abas.

O processamento da captura não depende da saída de som selecionada no macOS. A extensão usa um contexto de áudio silencioso para gerar o PCM e tenta reproduzir o áudio da aba em um contexto separado. Portanto, uma falha de uma saída física pode deixar a reprodução inaudível, mas não deve interromper a gravação. Se o próprio Chrome não conseguir criar o stream de `tabCapture`, essa falha ocorre antes dessa separação e continua sendo reportada como falha de captura.

Essa separação foi confirmada em uma captura real pelo popup no Chrome em 10/12/2026: após aproximadamente 20 segundos, os arquivos brutos `tab.pcm` e `mic.pcm` tinham 2.392.320 bytes cada, com amostras não-zero nos dois canais. A sessão WebSocket foi encerrada normalmente ao clicar em **Parar**.

### 2. Processar (transcrever + diarizar + notas)

No chat do OpenWork, peça:

> **"processa a gravação de hoje"** (ou "processa a última gravação", ou "processa <nome>", ou "processa as pendentes")

O agente inicia um job local independente do tempo limite da resposta do chat. O worker continua processando em segundo plano e salva, dentro da pasta do evento:
- `99_material/<evento>/transcricoes/<nome>.md` — falas diarizadas com timestamps
- `99_material/<evento>/notas/<nome>.md` — resumo executivo, tópicos, decisões, plano de ação

As notas começam com uma lista de participantes derivada da transcrição. O canal do microfone é diarizado separadamente e, quando a correspondência com um `SPEAKER_XX` do áudio misturado é segura, ele aparece como `Felipe Armel (SPEAKER_XX)`; sem evidência suficiente, a lista mantém apenas os rótulos e nenhum nome é inferido. Se você pedir uma versão Word ou a identificação dos participantes, os nomes informados podem ser incluídos sem adivinhar a correspondência dos rótulos.

O processamento é iniciado somente quando você pede, para uma gravação ou para o snapshot atual de todas as pendentes. Em lote, os eventos são processados um por vez. Não há agendamento recorrente.

**Geração de notas com map-reduce:** reuniões longas são divididas em **blocos de ~10 min com 2 min de sobreposição** — cada bloco é resumido separadamente (map) e os resumos são consolidados no documento final (reduce). Isso reduz o tempo de processamento em **~87%** (26 min → 3,5 min numa reunião de 39 min) e **melhora a qualidade** (o modelo não perde detalhes do meio da reunião). Reuniões curtas (≤ 10 min) usam o prompt único direto, sem overhead.

O mesmo prompt é usado nos modelos local e Cloud. Ele exige preservar nomes, empresas, números, datas, decisões, responsáveis e prazos, sem inventar informações, mantendo a saída concisa.

Você também pode pedir para usar um ID de modelo diferente em uma gravação específica; o override vale apenas para aquele job e não altera `config.yaml`.

### 3. Acompanhar o processamento

- O comando inicial retorna um `job_id`; o job local continua mesmo depois que a resposta do chat termina ou o OpenWork fecha.
- Para consultar jobs recentes, inclusive em uma conversa nova: `.venv/bin/python scripts/07_processar.py status`. A lista corrente omite eventos marcados como `deleted`; para auditoria, `status --job-id <job_id>` mantém o histórico completo do manifesto. Se uma pasta terminal for removida por outro meio, a listagem reconcilia o manifesto; eventos ativos não são alterados.
- Para acompanhar o estado em uma página, abra **http://127.0.0.1:8765/painel**. O painel atualiza automaticamente a cada 3 segundos e organiza eventos em cinco colunas: **Aguardando**, **Em andamento**, **Revisão**, **Concluído** e **Com atenção**. Cada pasta de evento aparece uma única vez, usando o estado do job mais recentemente atualizado para aquele evento; os filtros são aplicados depois dessa escolha, sem trazer de volta tentativas históricas. Em cada cartão, confira o nome e a data/hora do evento, o estado ou etapa atual, erros e os artefatos disponíveis. **Abrir transcrição** e **Abrir notas** abrem os arquivos no leitor do Orca. O servidor procura o CLI no `PATH` e no bundle `/Applications/Orca.app`; se ele estiver indisponível, o painel informa a falha e não abre o aplicativo padrão do macOS. **Detalhes do job** inclui o nome literal da pasta e um botão quadrado de copiar ao lado; ele copia o identificador exato para a área de transferência, inclusive em eventos pendentes sem job. ID do job, horário de atualização e etapas concluídas aparecem quando existem. O disclosure permanece aberto durante as atualizações automáticas até ser fechado pela pessoa. `completed_with_errors` aparece como **Concluído parcialmente** na coluna **Com atenção**.
- Ao lado de **Atualizar**, informe a idade em dias e clique **Remover áudios elegíveis** para fazer uma verificação manual. O campo inicia com `limpeza.dias_retencao_audio` do `config.yaml`; uma alteração vale apenas para aquela execução. Depois da confirmação, o painel remove somente `audio/` quando o WAV mais recente passou do limite, a transcrição diarizada e as notas finais são válidas e não há job, worker ou gravação ativa. A limpeza coordena seus locks com a exclusão e revalida o evento antes de gravar o estado, evitando ressuscitar uma pasta excluída. Transcrições, notas e arquivos fora de `audio/` são preservados. O evento continua na coluna correspondente ao status original, com **Áudio removido · notas preservadas**.
- A lixeira no canto inferior direito de cada cartão apaga permanentemente a pasta completa do evento após digitar exatamente `EXCLUIR`. A ação fica desabilitada quando o evento **ou o job** está na fila, em execução ou aguardando revisão de falantes; no servidor, também é recusada durante uma gravação WebSocket ativa. O endpoint só aceita eventos atuais do painel (jobs projetados ou pendências com áudio), nunca diretórios de controle ou pastas arbitrárias; caminhos simbólicos também são rejeitados. Locks coordenam criação/submissão, captura, worker e retenção; são abertos por descritores sem seguir symlinks e revalidados nos limites de mutação. Na exclusão, a entrada é conferida contra o inode bloqueado, movida para um nome temporário exclusivo e removida pelo descritor do evento, evitando apagar uma pasta irmã que ocupe o nome original durante a corrida. Persistência de jobs/estado e logs usa abertura relativa a descritores quando há um guard. O histórico dos jobs e eventos irmãos é preservado, e o evento removido some das listas correntes do painel e da CLI.
- O painel não inicia nem retoma o processamento; isso continua sendo feito no chat ou pela CLI. Eventos antigos sem áudio e sem estado de retenção persistido continuam ocultos.
- No seletor compacto de **Período**, aplique **Últimos X dias/semanas/meses** ou escolha um intervalo personalizado inclusivo **De / Até**; qualquer extremo pode ficar em branco. Dias e semanas contam datas até hoje; meses subtraem meses de calendário, ajustando dias inexistentes ao fim do mês. O seletor de **Status** permite marcar vários estados; nenhum marcado inclui todos, e vários status são combinados com OR. Período e status são combinados com AND; intervalo invertido não retorna eventos. Os filtros são locais e não persistem entre sessões. As etapas aparecem como `Transcrevendo áudio`, `Diarizando`, `Tratando falantes`, `Aguardando revisão de falantes` e `Criando nota`.
- Eventos antigos sem áudio e sem metadado de retenção não são exibidos. Quando a retenção removeu o áudio, o evento permanece na coluna correspondente ao status original com **Áudio removido · notas preservadas**; se estava concluído, continua em **Concluído**, sem trocar o status de processamento. A listagem reconcilia manifestos: eventos em jobs não ativos cuja pasta inteira foi removida recebem status `deleted` e deixam de aparecer; eventos ativos e eventos cuja pasta ainda existe são preservados. O painel depende do servidor local estar ligado.
- **Pendências** com áudio WAV e sem notas aparecem em **Aguardando**, independentemente dos filtros de período/status. Jobs `queued` também ficam nessa coluna, com rótulo próprio; jobs ativos aparecem na coluna de sua etapa. Se uma pendência também estiver em um job falho/interrompido visível, ela aparece somente em **Com atenção**; se o filtro ocultar esse job, a pendência continua em **Aguardando**. O quadro não inicia o processamento.
- Para retomar um job interrompido: `.venv/bin/python scripts/07_processar.py resume --job-id <job_id>`, `resume --evento <nome_base>` ou `resume --pendentes`. As saídas válidas e checkpoints existentes são reutilizados; em lotes, eventos tombstoned e eventos concluídos cuja retenção removeu o áudio são pulados, preservando os irmãos que ainda precisam de processamento. Se não houver eventos executáveis, nenhum worker é submetido.
- **Marcador de processado:** o evento só é concluído quando `notas/<evento>.md` foi gravado e validado. Um lote reporta separadamente sucessos e falhas.
- **Para listar pendências sem iniciar o processamento:** `.venv/bin/python scripts/06_pendentes.py`.
- **Repouso do Mac:** se o computador dormir, o job pausa e continua quando ele acordar. Esta mudança não impede o repouso, não acorda o Mac e não instala cron ou agenda recorrente.

### 4. Limpar material antigo

- **Manual:** use **Remover áudios elegíveis** no painel ou peça *"limpa o material"* no chat. A limpeza respeita o limite de `config.yaml` (5 dias nesta configuração) e só remove o áudio quando há transcrição diarizada e notas finais válidas e não existe job, worker ou gravação ativa nem evento aguardando revisão de falantes.
- **Automático:** a automação diária (08:00) usa os mesmos critérios e mantém transcrições, notas e arquivos fora de `audio/`.

---

## 🤖 Fluxo atual (automações)

| Horário | Automação | O que faz |
|---|---|---|
| **08:00** | Limpeza de material | Apaga `audio/` somente de eventos além de `limpeza.dias_retencao_audio` com transcrição diarizada e notas válidas, sem job ativo e fora de revisão de falantes (5 dias nesta configuração) |

> **Processamento de gravações:** sob demanda no chat; a execução local é desacoplada do timeout do chat. Não há processamento agendado.

**Fluxo do dia a dia:**
1. `./start.sh` → servidor de pé
2. Gravar reuniões/aulas durante o dia (extensão + toaster)
3. Pedir *"processa as pendentes"* no chat (ou processar cada gravação individualmente)
4. **08:00** — limpeza automática dos áudios elegíveis; também é possível iniciar uma verificação manual no painel
5. As notas ficam em `99_material/<evento>/notas/`

> ⚠️ **Importante:** a automação de limpeza roda apenas com o **OpenWork Desktop aberto e conectado** (o processamento é local). Se o app estiver fechado no horário, a execução é perdida — mas você pode pedir *"limpa o material"* no chat a qualquer momento.

---

## 📦 Dependências de runtime

| Componente | Dependência | Versão atual | Onde |
|---|---|---|---|
| **Runtime** | Python | 3.12 | Homebrew: `brew install python@3.12` |
| **Servidor** | fastapi | 0.115.* | `server/requirements.txt` |
| **Servidor** | uvicorn[standard] | 0.30.* | `server/requirements.txt` |
| **Servidor** | websockets | 12.* | `server/requirements.txt` |
| **Pipeline** | faster-whisper | 1.2.1 | `scripts/requirements.txt` |
| **Pipeline** | av (PyAV) | `<19` | `scripts/requirements.txt` |
| **Pipeline** | pyannote.audio | 4.2.0 | `scripts/requirements.txt` |
| **Pipeline** | huggingface-hub | 0.28.1 | `scripts/requirements.txt` |
| **Pipeline** | torch / torchaudio | 2.9.1 | `scripts/requirements.txt` |
| **Pipeline** | torchcodec | 0.8.1 | `scripts/requirements.txt` |
| **Pipeline** | numpy | 2.2.6 | `scripts/requirements.txt` |
| **Pipeline** | soundfile | 0.14.0 | `scripts/requirements.txt` |
| **Pipeline** | PyYAML | 6.0.4 | `scripts/requirements.txt` |
| **Pipeline** | python-dotenv | 1.2.4 | `scripts/requirements.txt` |
| **Pipeline** | notebook | 7.6.6 | `scripts/requirements.txt` |
| **Testes** | pytest | 8.4.2 (pipeline), 8.* (servidor) | `scripts/requirements.txt`, `server/requirements.txt` |
| **Sistema** | ffmpeg | 8.x (brew) | `brew install ffmpeg` |
| **Sistema** | Servidor LLM | — | llama.cpp, LM Studio, Ollama local/cloud, OpenRouter ou provider `games`, conforme o perfil ativo |
| **Sistema** | Chrome | — | Extensão MV3 |
| **Sistema** | HuggingFace token | — | `.env` (`HUGGINGFACE_TOKEN=`) |
| **Orquestração** | OpenWork Desktop / OpenCode CLI | — | Skills + automações (ver nota acima) |

**Modelo de notas ativo:** perfil `llama-cpp`, modelo `qwen4-35b-a3b-q4_k_m`. Os modelos dos perfis alternativos, incluindo `games`, são definidos em `llm.providers` no `config.yaml`.

**Modelos do Whisper:** o padrão atual é `turbo` (alias de `large-v3-turbo`). O `faster-whisper` também aceita modelos como `tiny`, `base`, `small`, `medium`, `large-v3` e variantes compatíveis; o idioma de transcrição do pipeline está fixado em português. Configure em `whisper.model` no `config.yaml`.

---

## ⚙️ Configuração (`config.yaml`)

| Chave | Descrição | Padrão |
|---|---|---|
| `whisper.model` | ID de modelo aceito pelo `faster-whisper` | `turbo` |
| `diarizacao.min_speakers` / `max_speakers` | Limites de falantes (null = automático) | `null` |
| `llm.active` | Perfil ativo: `llama-cpp`, `games-llama-cpp`, `ollama-local`, `ollama-cloud`, `llm-studio`, `openrouter` ou `games` | `ollama-cloud` (configuração atual; padrão do projeto: `llama-cpp`) |
| `llm.providers.<perfil>.connect_timeout_seconds` / `read_timeout_seconds` | Timeout por chamada do LLM: conexão / espera pela resposta | `30` / `1200` segundos |
| `llm.providers.llama-cpp` | llama.cpp compatível com OpenAI: URL e modelo padrão | `qwen4-35b-a3b-q4_k_m` |
| `llm.providers.ollama-local` | Ollama local: URL e modelo | `qwen3.6:35b-a3b-q4_K_M` |
| `llm.providers.ollama-cloud` | Ollama Cloud: URL, modelo, chave, tokens e raciocínio | `glm-5.3-flash:cloud` |
| `llm.providers.llm-studio` | LM Studio: URL e modelo compatíveis com OpenAI | `qwen3.8-27b-splash` |
| `llm.providers.openrouter` | OpenRouter: URL, modelo, chave, tokens e tentativas | `MiMo-V2.6-Flash` |
| `llm.providers.games` | Servidor llama.cpp separado para o provider de jogos | `qwen3-6-35b-a3b-uncensored-heretic-native-mtp-preserved-apex-i-compact` |
| `llm.providers.games-llama-cpp` | Segundo servidor llama.cpp compatível com OpenAI: URL e ID exato retornado por `/v1/models` | `qwen4-35b-a3b-q4-k-m` |
| `limpeza.dias_retencao_audio` | Dias de retenção medidos pela modificação do WAV mais recente; exige transcrição diarizada e notas válidas e preserva jobs ativos ou em revisão de falantes | `5` (configuração atual) |

---

## 🧪 Testes

```bash
.venv/bin/python -m pytest scripts/ server/ native_host/ -v
node --test extension/*.test.js server/dashboard/*.test.js
```

Cobre: pipeline e scripts (incluindo `native_host/`) com pytest, além dos testes da extensão Chrome com Node.js.

Validação atual: **197 testes Python passaram, 1 foi ignorado; 62 testes Node passaram**.

---

## 🔧 Troubleshooting

| Problema | Solução |
|---|---|
| Popup diz "Servidor offline" | Use o botão **Ligar servidor** no popup ou peça *"sobe o servidor"* no chat; não rode `./start.sh` em primeiro plano |
| `/painel` retorna 404 após uma atualização | Reinicie o servidor pelo chat com *"sobe o servidor"*; confirme `curl http://127.0.0.1:8765/health` e abra novamente `http://127.0.0.1:8765/painel` |
| `Python 3.12 não encontrado` | Instale com `brew install python@3.12` e abra um novo terminal para atualizar o `PATH` |
| `.venv` usa outra versão do Python | O inicializador não substitui ambientes existentes. Preserve ou faça backup do `.venv` e recrie-o explicitamente com `python3.12 -m venv .venv`; depois reinstale `server/requirements.txt` e `scripts/requirements.txt` |
| Diarização falha com erro de acesso/token | Aceite as condições do [Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) na sua conta HuggingFace e configure no `.env` um token Read válido (`HUGGINGFACE_TOKEN`) |
| Whisper muito lento | Escolha um modelo menor, como `small` ou `base`, em `whisper.model` no `config.yaml` |
| Notas falham | Confira se o provedor selecionado em `llm.active` está acessível e, se necessário, se a variável configurada em `api_key_env` está disponível |
| Diarização com rótulos demais | Ajuste `diarizacao.min_speakers`/`max_speakers` no `config.yaml` |
| Gravação interrompida (aba fechada) | O que chegou ao servidor é salvo mesmo assim — processe o arquivo parcial |

---

## 🗺️ Mapa do projeto

Veja [mapa.md](mapa.md) para a descrição detalhada de todas as skills e scripts.

---

## 🔮 Evoluções futuras (fora do escopo atual)

- **Mapa de vozes** — gravar 10s de cada pessoa e rotular com nomes reais ("voz da Ana")
- Detecção automática de início de reunião
- Interface web para revisar/editar transcrições
- Suporte a apps desktop (Teams/Zoom instalados)
