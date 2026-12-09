# Migração para Community-1 e Python 3.12 — desenho

## Contexto

O pipeline de diarização usa atualmente `pyannote/speaker-diarization-3.1`,
`pyannote.audio` 3.4 e um ambiente local Python 3.9.6. O modelo e as
dependências atuais não atendem à decisão de tornar Python 3.12 o padrão do
projeto nem à avaliação do modelo `pyannote/speaker-diarization-community-1`.

A integração existente inclui diarização principal, extração de embeddings e
fusão conservadora, diarização auxiliar do canal do microfone, revisão humana
dos rótulos e inicialização pelo servidor e pelo host nativo. A atualização do
`pyannote.audio` para a série 4.x altera requisitos de runtime e interfaces
consumidas por mais de um desses componentes.

Há um job legado ativo para `2026_12_04_13_15_Checkpoint_Raltton`, ainda
executando com o ambiente Python 3.9.6. O processamento desse evento e seus
artefatos existentes não podem ser interrompidos ou sobrescritos pela
validação da migração.

As especificações de diarização conservadora e revisão de participantes já
definem as políticas de identidade: não impor contagem fixa de falantes,
preferir evidência consistente em vários segmentos e manter a confirmação
humana antes de gerar notas com nomes.

## Objetivos

- Tornar Python 3.12 o runtime padrão documentado e usado pelos inicializadores
  do projeto.
- Usar `pyannote/speaker-diarization-community-1` com uma versão compatível de
  `pyannote.audio` 4.x e suas dependências.
- Adaptar os consumidores da API do pyannote 4.x sem remover o pós-processamento
  conservador, o mapeamento auxiliar de microfone ou a revisão humana existente.
- Preservar rótulos distintos quando a evidência for insuficiente; o roster de
  participantes serve para associar nomes, nunca para limitar a quantidade de
  falantes.
- Avaliar o novo modelo no áudio do Checkpoint Raltton em staging, sem
  sobrescrever materiais existentes.
- Promover o runtime novo somente depois de concluído o job legado, revisada a
  saída de staging e aprovadas as suítes de teste.

## Fora de escopo

- Interromper, retomar com outro ambiente ou reprocessar o job legado ativo.
- Substituir ou reorganizar materiais em `99_material/`.
- Redesenhar o fluxo de revisão humana ou remover a confirmação antes das notas.
- Impor número mínimo ou máximo de falantes com base no roster.
- Tornar automática a associação de nomes sem evidência ou confirmação humana.
- Alterar provedores LLM, transcrição Whisper ou a arquitetura geral de captura.
- Promover o ambiente Python 3.12 antes de satisfazer os critérios definidos
  nesta especificação.

## Desenho proposto

### Runtime e dependências

Python 3.12 será a versão padrão para instalação, documentação e inicialização
do projeto. `start.sh` criará ou usará o ambiente virtual com um executável
Python 3.12 explícito, em vez de escolher um `python3` genérico. O host nativo
também chamará Python 3.12 explicitamente. O caminho do servidor e os scripts
de processamento deverão ser compatíveis com essa versão.

As dependências do pipeline serão atualizadas para uma combinação compatível
com `pyannote.audio` 4.x e Community-1. A especificação de implementação deverá
fixar versões reproduzíveis, respeitando os requisitos identificados para
`pyannote.audio` 4.0.4: Python >=3.10, `torch` >=2.8.0,
`torchaudio` >=2.8.0 e `huggingface-hub` >=0.28.1. O conjunto final de versões
deve ser validado no macOS alvo, inclusive no caminho Metal/MPS utilizado pelo
projeto.

README e instruções de instalação serão atualizados para Python 3.12, modelo
Community-1 e aceite dos termos correspondentes no Hugging Face. O token
Hugging Face continuará exclusivamente em variável de ambiente; nenhum segredo
será gravado em configuração, log ou documentação.

### Integração da diarização

`scripts/02_diarizar.py` carregará Community-1 pela API suportada no
`pyannote.audio` 4.x e converterá explicitamente seu resultado para o formato
interno de segmentos consumido pelo restante do pipeline. A configuração
central selecionará Community-1 como modelo principal.

Os componentes que dependem direta ou indiretamente das APIs antigas serão
adaptados e testados: fusão e embeddings em `scripts/fundir.py`, diarização do
microfone em `scripts/mapear_microfone.py` e os caminhos compartilhados usados
por alinhamento e revisão. A adaptação preservará os limites entre diarização,
decisões de fusão, associação de nomes e revisão humana.

Community-1 não será tratado como fonte de uma confiança calibrada por falante.
A fusão automática continuará exigindo evidência forte e consistente em
múltiplos segmentos. A prioridade qualitativa é evitar confundir pessoas
(aproximadamente 85%) acima de evitar fragmentação excessiva (aproximadamente
15%). Quando a evidência for ambígua, os rótulos permanecerão separados para
revisão; não haverá fusão para satisfazer a contagem do roster.

A configuração central explicitará o limiar conservador de fusão `0.85`, em
coerência com o default da lógica de fusão. A absorção de fragmentos também
usará esse limiar, salvo se testes demonstrarem a necessidade de parâmetro
separado. Não haverá fallback silencioso para um limiar baixo quando a
configuração estiver ausente.

### Validação isolada e promoção

A instalação e os testes ocorrerão inicialmente em um ambiente Python 3.12
isolado, sem substituir o `.venv` legado. A avaliação do Checkpoint Raltton
escreverá saídas em staging, fora dos caminhos existentes de transcrições,
revisão e notas. Os artefatos originais serão tratados como somente leitura.

A revisão comparará os rótulos e segmentos resultantes, fusões automáticas,
fragmentação, consistência entre trechos e interação com as pistas do
microfone. A avaliação não exigirá uma contagem predeterminada de falantes.
Identidades e correspondências de nomes continuarão sujeitas à confirmação
humana já existente.

A promoção para o ambiente padrão só poderá ocorrer após:

1. o job legado deixar de estar ativo;
2. a saída em staging ser revisada e considerada aceitável, sem fusões
   incorretas conhecidas;
3. os testes Python, Node e launchd documentados passarem;
4. a execução do inicializador e do host nativo confirmar o uso explícito de
   Python 3.12.

Se houver incompatibilidade ou qualidade insuficiente, o runtime antigo
permanece como padrão e o novo ambiente isolado pode ser corrigido sem alterar
o job ou os artefatos existentes.

## Fluxo de dados

1. O ambiente Python 3.12 isolado instala as dependências fixadas do pipeline.
2. Community-1 processa o áudio e sua saída é normalizada ao formato interno.
3. A fusão conservadora e o mapeamento auxiliar de microfone processam as
   evidências disponíveis sem impor contagem de falantes.
4. O fluxo existente produz o pacote de revisão humana; nomes não confirmados
   não são aplicados às notas.
5. O evento de teste grava resultados em staging separado dos materiais
   existentes.
6. A saída e as suítes são avaliadas; o job legado continua usando seu runtime
   atual até terminar.
7. Depois dos critérios de promoção, os inicializadores passam a usar o
   ambiente Python 3.12 como padrão.

## Falhas e casos-limite

- **Python 3.12 indisponível:** falhar com instrução clara; não recuar
  silenciosamente para outro interpretador.
- **Token ou acesso ao modelo ausente:** informar o requisito de acesso sem
  exibir o token nem registrar seu valor.
- **API ou resultado incompatível:** falhar explicitamente na fronteira de
  normalização, sem persistir diarização parcial como resultado final.
- **Sem evidência suficiente para fusão:** preservar os rótulos e submetê-los à
  revisão; não compensar a incerteza com a contagem esperada de participantes.
- **Falha em staging:** preservar o ambiente legado e todos os materiais
  existentes; não promover automaticamente o ambiente novo.
- **Job legado ainda ativo:** bloquear a promoção e manter seu `.venv`
  inalterado.
- **Saída de staging ambígua:** não inferir nomes; manter o fluxo de revisão
  humana antes das notas.

## Testes e critérios de aceitação

- Dependências fixadas instalam em um ambiente isolado com Python 3.12 no macOS
  alvo.
- Testes verificam que a saída Community-1 é normalizada corretamente para o
  formato interno e que erros de API/resultados inválidos falham explicitamente.
- Testes de regressão cobrem o caminho de embeddings/fusão e a diarização do
  microfone com as interfaces do pyannote 4.x.
- Testes confirmam que evidência insuficiente não funde pessoas e que a
  quantidade de clusters não é limitada pelo roster.
- `config.yaml` declara limiar conservador de fusão `0.85`; configuração ausente
  usa o default conservador da lógica, sem fallback para `0.5`.
- Um rótulo confirmado pelo usuário continua respeitado; a saída automática não
  introduz associação de nomes sem evidência ou confirmação.
- A avaliação do Checkpoint Raltton roda em staging e preserva os materiais
  originais.
- README, `start.sh` e host nativo identificam Python 3.12 como padrão; a
  inicialização não escolhe silenciosamente outra versão.
- A promoção permanece bloqueada enquanto o job legado estiver ativo.
- Executar as suítes documentadas:
  `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`,
  `node --test extension/*.test.js` e os testes launchd existentes.

## Decisões e trade-offs

- Usar um ambiente isolado primeiro adiciona trabalho de instalação, mas
  protege o job legado de incompatibilidades de runtime e dependências.
- Atualizar os consumidores afetados junto com a dependência mantém o formato
  interno estável e evita espalhar detalhes da API do pyannote 4.x pelo
  pipeline.
- Priorizar identidade correta pode deixar rótulos duplicados para a revisão
  humana; isso é preferível a fundir pessoas diferentes.
- O roster ajuda a nomear participantes, mas não substitui evidência acústica
  nem define o número de clusters.
- A avaliação em staging reduz o risco de sobrescrever dados, mas a promoção
  depende de revisão humana além de testes automatizados.
