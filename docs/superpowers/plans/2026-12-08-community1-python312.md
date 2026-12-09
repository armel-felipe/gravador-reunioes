# Migração para Community-1 e Python 3.12 — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrar a diarização para `pyannote/speaker-diarization-community-1` e estabelecer Python 3.12 como runtime padrão, validando o resultado isoladamente antes de qualquer promoção.

**Architecture:** Normalizar a saída pyannote 4.x numa fronteira explícita que mantenha os segmentos internos atuais (`start`, `end`, `speaker`). Atualizar e fixar dependências compatíveis num ambiente isolado; preservar fusão conservadora, mapa do microfone e revisão humana; só depois avaliar o áudio em staging e trocar os inicializadores.

**Tech Stack:** Python 3.12, `pyannote.audio` 4.x, PyTorch/torchaudio, Hugging Face Hub, pytest, Node.js tests, macOS launchd.

## Global Constraints

- Python 3.12 é o runtime padrão; inicializadores falham claramente se Python 3.12 não estiver disponível e não recuam silenciosamente para outro interpretador.
- Usar `pyannote/speaker-diarization-community-1` e `pyannote.audio` 4.x; `torch>=2.8.0`, `torchaudio>=2.8.0`, `huggingface-hub>=0.28.1`.
- Não interromper nem trocar o ambiente do job legado `3aaf9b32d9fe4382a2fd8f582c2d80d9`.
- Não sobrescrever nem reorganizar arquivos existentes em `99_material/`; avaliação em staging usa uma cópia de trabalho e diretórios de saída separados.
- O roster não determina contagem mínima ou máxima de falantes; sem evidência forte, manter rótulos separados para revisão humana.
- Não persistir nem expor o token Hugging Face em config, logs, documentos ou resultados de teste.
- A promoção é bloqueada até o job legado terminar, a saída ser revisada e todas as verificações passarem.

---

## Mapa de arquivos

- `scripts/requirements.txt`: fixa versões compatíveis de pyannote, Hugging Face Hub, PyTorch/torchaudio e dependências relacionadas.
- `scripts/02_diarizar.py`: carrega Community-1, configura dispositivo/opções válidas e grava o formato de diarização interno.
- `scripts/fundir.py`: carrega o modelo de embeddings pela API compatível e mantém as decisões conservadoras/auditáveis.
- `scripts/mapear_microfone.py`: consome o retorno do diarizador Community-1 no canal auxiliar.
- `scripts/test_diarizar.py` (novo): testes isolados da normalização/API de diarização usando doubles; não baixa modelos.
- `scripts/test_fundir.py`: testes de carregamento/uso de embeddings e regressões de fusão.
- `scripts/test_mapear_microfone.py`: testes do adaptador usado pela diarização do microfone.
- `config.yaml`: seleciona Community-1, conserva limites automáticos (`null`) e explicita o limiar conservador de fusão `0.85`.
- `start.sh`: exige Python 3.12 para criar o `.venv` e instala servidor e pipeline.
- `native_host/native_host.sh`: exige Python 3.12 para iniciar `server_control.py`.
- `native_host/test_server_control.py`: protege o contrato do host; adicionar cobertura para a seleção explícita do runtime no shell via teste de integração leve ou script testável.
- `README.md`: pré-requisito, instruções de instalação, termos do modelo, tabela de dependências e troubleshooting.
- `.gitignore` ou configuração equivalente: garantir que o ambiente Python 3.12 de staging não seja versionado, se o caminho escolhido estiver dentro do repositório.

## Task 1: Definir a fronteira compatível com pyannote 4.x

**Arquivos:**
- Criar: `scripts/test_diarizar.py`
- Modificar: `scripts/02_diarizar.py`
- Modificar: `scripts/test_fundir.py`
- Modificar: `scripts/fundir.py`
- Modificar: `scripts/test_mapear_microfone.py`
- Modificar: `scripts/mapear_microfone.py`

**Interfaces:**
- Consumir a saída da API Community-1 (`Annotation`/objeto de diarização produzido pela versão fixada).
- Produzir lista interna de dicionários `{"start": float, "end": float, "speaker": str}`; esse formato continua sendo o contrato para fusão, alinhamento, revisão e JSON persistido.
- Preservar a API de `fundir_por_embedding_com_auditoria(...)` e `mapear_evento(...)`, salvo necessidade comprovada e coberta por testes.

- [ ] **Passo 1: Escrever testes de normalização e configuração**

  Em `scripts/test_diarizar.py`, testar com `pytest` e objetos fake:
  - converter segmentos com tempos fracionários para `start`/`end` arredondados a duas casas e preservar o rótulo;
  - tratar resultado vazio como lista vazia;
  - propagar erro para resultado sem tracks/labels válidos, em vez de persistir JSON parcial;
  - construir kwargs de inferência sem `min_speakers`/`max_speakers` quando ambos forem `null`.

- [ ] **Passo 2: Rodar o teste novo e confirmar falha inicial**

  Executar `python3.12 -m pytest scripts/test_diarizar.py -q`. Esperado: falha porque o adaptador testável ainda não existe.

- [ ] **Passo 3: Implementar adaptador pequeno e explícito**

  Extrair em `scripts/02_diarizar.py` uma função pura, por exemplo `normalizar_diarizacao(resultado)`, e uma função para preparar kwargs de inferência. A conversão deverá seguir a API documentada para a versão 4.x fixada. Remover imports/classes PyTorch antigos de `add_safe_globals` somente se não forem necessários para carregar Community-1; não adicionar permissões globais novas sem necessidade demonstrada.

- [ ] **Passo 4: Adaptar carregamento do modelo**

  Atualizar o carregamento para o argumento de autenticação suportado pela versão fixada, manter a seleção CPU/MPS/CUDA existente, e garantir que `Pipeline.to(device)` seja aplicado antes da inferência. A configuração de quantidade de falantes continua sendo automática por padrão; parâmetros `min_speakers` e `max_speakers` só são passados quando explicitamente configurados.

- [ ] **Passo 5: Rodar os testes de diarização isolados**

  Executar `python3.12 -m pytest scripts/test_diarizar.py -q`. Esperado: todos os testes passam sem rede, token ou pesos do modelo.

- [ ] **Passo 6: Adaptar embedding e diarização auxiliar**

  Ajustar `carregar_modelo_embedding` em `scripts/fundir.py` e `_diarizar` em `scripts/mapear_microfone.py` para as interfaces e argumentos da dependência fixada. Usar o mesmo contrato interno de segmentos e não mudar a política de desconhecido do mapa de microfone.

- [ ] **Passo 7: Rodar as regressões de fusão e microfone**

  Executar `python3.12 -m pytest scripts/test_fundir.py scripts/test_mapear_microfone.py -q`. Esperado: testes existentes de evidência, dimensionalidade, estado `unknown` e novos testes das APIs passam.

## Task 2: Fixar dependências e configurar Python 3.12 isolado

**Arquivos:**
- Modificar: `scripts/requirements.txt`
- Revisar: `server/requirements.txt`
- Modificar: `config.yaml`
- Modificar: `.gitignore` somente se necessário

**Interfaces:**
- Produzir um conjunto reproduzível de dependências que instala em Python 3.12 e satisfaz as APIs usadas na Task 1.
- Configuração de diarização usa `pyannote/speaker-diarization-community-1`, com parâmetros de número de falantes nulos por padrão.

- [ ] **Passo 1: Preparar diretório isolado fora de `.venv` legado**

  Confirmar que o job legado não depende do ambiente novo. Criar o ambiente de staging em um caminho próprio, por exemplo `.venv-py312-staging`, sem renomear, apagar ou atualizar `.venv`. Confirmar que o caminho fica ignorado pelo Git antes de instalar pacotes.

- [ ] **Passo 2: Fixar dependências compatíveis**

  Atualizar `scripts/requirements.txt` para versões testadas de `pyannote.audio` 4.x, `torch`, `torchaudio` e `huggingface-hub`, observando os pisos `torch>=2.8.0`, `torchaudio>=2.8.0` e `huggingface-hub>=0.28.1`. Manter as restrições necessárias de NumPy e faster-whisper somente se a resolução completa confirmar compatibilidade. Não editar `server/requirements.txt` sem uma incompatibilidade demonstrada.

- [ ] **Passo 3: Atualizar configuração do modelo e limiar conservador**

  Mudar `diarizacao.model` para `pyannote/speaker-diarization-community-1`; manter `min_speakers: null` e `max_speakers: null`; mudar `limiar_fusao` de `0.5` para `0.85`, que é o valor conservador explícito definido na especificação anterior. A absorção de fragmentos usa o mesmo default, salvo se testes justificarem parâmetro separado. Adicionar teste que confira o valor carregado da configuração e que configuração ausente não caia silenciosamente para `0.5`. O ajuste não pode ser derivado da contagem de falantes do evento.

- [ ] **Passo 4: Criar o ambiente e resolver dependências**

  Executar:

  ```bash
  python3.12 -m venv .venv-py312-staging
  .venv-py312-staging/bin/python -m pip install --upgrade pip
  .venv-py312-staging/bin/python -m pip install -r server/requirements.txt -r scripts/requirements.txt
  .venv-py312-staging/bin/python -m pip check
  ```

  Esperado: instalação completa e `pip check` sem conflitos. Se a resolução falhar por conflito entre Torch/torchaudio/NumPy, ajustar os pins e repetir antes de avançar.

- [ ] **Passo 5: Verificar versões e recursos de execução**

  Executar um comando Python que imprima apenas versões de Python, torch, torchaudio, pyannote.audio e huggingface_hub, e os booleanos `torch.backends.mps.is_available()` e `torch.cuda.is_available()`. Não imprimir ambiente completo nem valores de variáveis secretas.

- [ ] **Passo 6: Rodar testes de processamento no ambiente isolado**

  Executar `.venv-py312-staging/bin/python -m pytest scripts/ server/ native_host/ -v`. Esperado: todos os testes passam; os testes de integração launchd permanecem condicionais à variável `RUN_LAUNCHD_INTEGRATION=1`.

## Task 3: Tornar os inicializadores explícitos e atualizar instruções

**Arquivos:**
- Modificar: `start.sh`
- Modificar: `native_host/native_host.sh`
- Modificar: `native_host/test_server_control.py` e/ou adicionar teste dedicado ao script shell
- Modificar: `README.md`

**Interfaces:**
- `start.sh` só cria `.venv` com Python 3.12; nunca muda um `.venv` existente automaticamente.
- `native_host/native_host.sh` inicia `server_control.py` com Python 3.12 explícito.
- As instruções documentam Community-1, Python 3.12 e os termos de acesso ao modelo.

- [ ] **Passo 1: Definir o comportamento quando Python 3.12 não existe**

  Adicionar teste para a resolução do comando Python, preferencialmente extraindo uma pequena função shell executável em testes ou validando o script com `PATH` temporário. O teste deve confirmar erro legível e status não zero se `python3.12` não for encontrado; não aceitar fallback para `python3`.

- [ ] **Passo 2: Atualizar `start.sh`**

  Antes de criar `.venv`, resolver `python3.12` com `command -v`; se ausente, mostrar instrução de instalação e sair. Criar `.venv` com o binário encontrado. Se `.venv` já existir, não o apagar nem atualizá-lo automaticamente; validar sua versão e interromper com instrução de recriação controlada se não for Python 3.12. Manter a inicialização do servidor via launchd conforme as instruções operacionais existentes.

- [ ] **Passo 3: Atualizar o host nativo**

  Fazer `native_host/native_host.sh` resolver e exigir `python3.12`, então executar `server_control.py` com esse interpretador. Manter protocolo Native Messaging, caminhos e ações inalterados.

- [ ] **Passo 4: Rodar testes do host e validação de shell**

  Executar `.venv-py312-staging/bin/python -m pytest native_host/ -v` e `bash -n start.sh native_host/native_host.sh`. Esperado: testes passam e ambos os scripts têm sintaxe válida. Rodar o teste de ausência de Python 3.12 em ambiente controlado e confirmar status não zero.

- [ ] **Passo 5: Atualizar documentação**

  Em `README.md`, atualizar pré-requisito para Python 3.12, comando de instalação Homebrew, tabelas de dependências e instruções dos termos Hugging Face para Community-1 e os componentes necessários indicados pelo model card. Atualizar troubleshooting para refletir o modelo atual. Não copiar tokens, URLs privadas ou valores de `.env`.

- [ ] **Passo 6: Revisar referências obsoletas**

  Buscar no README e nos inicializadores `Python 3.11`, `speaker-diarization-3.1`, `segmentation-3.0`, `use_auth_token` e referências de dependência antiga. Remover apenas as instruções que deixaram de se aplicar; manter referências históricas em documentos de desenho quando necessárias.

## Task 4: Avaliar o Checkpoint Raltton em staging e aplicar gate de promoção

**Arquivos/artefatos:**
- Criar saída de staging fora de `99_material/` existente; usar diretório temporário aprovado e cópia de trabalho somente leitura do WAV.
- Não alterar: `99_material/2026_12_04_13_15_Checkpoint_Raltton/` original.
- Validar: relatórios temporários de diarização, fusão e mapa de microfone; logs sem token.

**Interfaces:**
- Entrada: cópia do WAV e, quando necessária para comparar, cópia somente leitura dos artefatos de referência confirmados pelo usuário.
- Saída: diarização JSON, relatório de fusões e mapa de microfone exclusivos de staging; não gravar notas finais.

- [ ] **Passo 1: Confirmar estado do job antes da avaliação**

  Consultar o estado do job `3aaf9b32d9fe4382a2fd8f582c2d80d9` pelos mecanismos operacionais documentados. Se ainda estiver ativo, não substituí-lo nem alterar seu ambiente; a avaliação pode usar o ambiente isolado, mas a promoção permanece bloqueada.

- [ ] **Passo 2: Criar staging e validar caminhos antes de executar**

  Criar diretório novo fora de `99_material/`, copiar somente o WAV necessário e confirmar que os caminhos de saída apontam exclusivamente para staging. Não executar o pipeline com o nome de evento original se isso direcionar gravações para seus caminhos padrão.

- [ ] **Passo 3: Executar Community-1 sem persistir notas**

  Usar `.venv-py312-staging/bin/python` e `HUGGINGFACE_TOKEN` herdado do ambiente seguro. Executar diarização, fusão e mapa de microfone sobre a cópia. Não imprimir valor do token e não executar etapa de geração de notas. Se o fluxo atual não permitir redirecionar saídas com segurança, primeiro adicionar suporte explícito a diretório de staging e teste; não contornar alterando material original.

- [ ] **Passo 4: Revisar a saída**

  Comparar segmentos, rótulos, fusões e consistência entre vários trechos; confirmar especialmente que falas de pessoas diferentes não foram fundidas. Verificar a correspondência de microfone apenas como pista auxiliar e preservar a confirmação explícita de `SPEAKER_03` como Rodrigo no job ativo. O resultado de staging não substitui essa confirmação. Registrar contagens e decisões, sem assumir que dois nomes exigem exatamente dois clusters.

- [ ] **Passo 5: Executar verificações finais**

  Com o ambiente staging:

  ```bash
  .venv-py312-staging/bin/python -m pytest scripts/ server/ native_host/ -v
  node --test extension/*.test.js
  ```

  Rodar a integração launchd separadamente apenas quando o estado do servidor permitir e quando autorizada a interação com launchd: `RUN_LAUNCHD_INTEGRATION=1 .venv-py312-staging/bin/python -m pytest scripts/test_processamento.py -k launchd -v`.

- [ ] **Passo 6: Aplicar gate de promoção**

  Se o job legado estiver ativo, se houver fusão incorreta conhecida, se staging tiver alterado arquivos originais ou se qualquer suíte falhar, não promover. Após job concluído, revisão aceitável e testes aprovados, obter confirmação do usuário antes de substituir/promover `.venv` legado, pois essa ação remove ou substitui ambiente pré-existente e é fora do escopo de validação automática.

- [ ] **Passo 7: Confirmar runtime promovido e estado final**

  Depois de uma promoção autorizada, confirmar `python --version` dentro do `.venv`, testar `start.sh`/host com Python 3.12 explícito e verificar que o diretório original do evento permaneceu intacto, exceto pelas alterações autorizadas do processamento legado. Relatar separadamente validação de staging e promoção efetiva.

## Revisão do plano

- **Cobertura da especificação:** runtime/dependências (Task 2), interfaces pyannote e formato interno (Task 1), fusão/microfone/revisão (Tasks 1 e 4), inicializadores/documentação (Task 3), staging, preservação, testes e gate de promoção (Task 4).
- **Placeholders:** não há `TBD`, `TODO` nem passos que autorizem gravação implícita nos materiais existentes. As versões concretas dos pins devem ser escolhidas com a resolução e instalação verificáveis no início da Task 2, obedecendo aos pisos definidos na especificação.
- **Consistência de interfaces:** `normalizar_diarizacao` e a função de kwargs são interfaces propostas pela Task 1; a lista de segmentos internos permanece estável e é consumida por fusão e mapa de microfone.
- **Gate de segurança:** staging pode ocorrer com o job legado ativo apenas no ambiente separado; a promoção não pode ocorrer antes do job terminar nem sem confirmação explícita para substituir `.venv`.
