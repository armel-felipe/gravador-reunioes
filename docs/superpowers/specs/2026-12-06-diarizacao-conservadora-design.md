# Diarização conservadora e resolução de rótulos duplicados

## Contexto

No evento `2026_12_04_13_15_Checkpoint_Raltton`, a diarização inicial do
pyannote continha 12 rótulos (`SPEAKER_00` a `SPEAKER_11`). Após o pós-processamento,
todos foram reduzidos a `SPEAKER_00`, e as notas passaram a indicar apenas um
participante. A configuração local tinha `diarizacao.limiar_fusao: 0.5`.

O pipeline tem duas etapas que podem unir falantes:

1. `fundir_por_similaridade` une rótulos quando embeddings ultrapassam um limiar.
   A fusão atual pode ser transitiva: A pode se juntar a B e B a C mesmo quando
   A e C não são suficientemente semelhantes.
2. `absorver_fragmentos` move clusters curtos para o cluster mais parecido sem
   exigir um nível mínimo absoluto de similaridade.

O objetivo não é simplesmente maximizar ou minimizar a quantidade de falantes.
É manter pessoas diferentes separadas e ainda resolver rótulos duplicados
quando houver evidência consistente.

## Objetivos

- Evitar que similaridade moderada ou uma cadeia de similaridades una pessoas
  diferentes.
- Continuar detectando e juntando rótulos duplicados quando a evidência entre
  os clusters for forte e consistente.
- Não absorver automaticamente um fragmento curto só porque algum destino é o
  mais parecido; exigir confiança mínima.
- Registrar decisões e incertezas de forma auditável.
- Cobrir o caso de regressão em que 12 rótulos não devem ser colapsados
  indevidamente em um único participante.

## Fora de escopo

- Trocar o modelo de diarização pyannote ou o modelo de embeddings.
- Inferir nomes reais de participantes a partir dos rótulos.
- Alterar a transcrição, os prompts de notas ou o mapeamento de voz do microfone,
  exceto pela leitura do resultado final da diarização.
- Impor um número mínimo de participantes: uma gravação genuinamente
  monofalante continua podendo resultar em um único rótulo.

## Desenho proposto

### Fusão de duplicatas

Manter a extração atual de embeddings por rótulo como ponto de partida, mas
substituir a fusão transitiva simples por fusão conservadora entre clusters.
Uma junção só será aceita quando a evidência de similaridade for suficiente
entre todos os membros dos clusters envolvidos, evitando que uma sequência de
pares limítrofes arraste falantes distintos para o mesmo grupo.

O limiar será configurável e conservador. O default do código já é `0.85`;
configuração ausente usará esse default. A configuração central do projeto
deverá deixar explícito um valor conservador, em vez de um valor baixo como
`0.5`. Os casos abaixo do limiar permanecerão separados; não haverá fallback
silencioso para unir o par.

### Absorção de fragmentos

Manter a regra de duração mínima para identificar clusters curtos, mas exigir
confiança absoluta mínima para absorvê-los. Se o melhor destino não alcançar o
limiar, o fragmento permanecerá como falante separado. O limiar será
configurável e usará o mesmo default conservador da fusão, salvo se os testes
evidenciarem que um parâmetro separado é necessário.

### Auditoria e segurança

Registrar para cada decisão automática: rótulos de origem, cluster de destino,
similaridade ou evidência usada, limiar aplicado e tipo de decisão (fusão de
duplicata ou absorção de fragmento). Registrar também contagens antes/depois e
os rótulos que ficaram sem fusão por baixa confiança.

Uma redução grande na contagem será sinalizada no log/relatório do
pós-processamento para facilitar diagnóstico. A contagem, por si só, não
bloqueará o resultado nem imporá dois falantes, pois há gravações legítimas com
uma só pessoa.

## Fluxo de dados

1. Pyannote produz a diarização inicial.
2. O pipeline extrai embeddings e calcula evidência entre rótulos.
3. A etapa conservadora une apenas clusters suficientemente semelhantes sem
   encadeamento por pares limítrofes.
4. Clusters curtos são absorvidos somente se superarem o limiar de confiança.
5. Os rótulos finais são normalizados em `SPEAKER_00`, `SPEAKER_01`, etc.
6. O pipeline persiste a diarização final e o registro auditável das decisões.
7. Alinhamento, transcrição formatada e notas usam os rótulos finais.

## Falhas e casos-limite

- Rótulo sem embedding: preservá-lo; não falhar nem fundi-lo por falta de dados.
- Sem destino acima do limiar para fragmento: preservar o rótulo.
- Embedding inválido ou similaridade não finita: não fundir e registrar a
  impossibilidade de decisão.
- Um único rótulo inicial: manter o caminho curto existente.
- Uma saída que reduza vários rótulos a um: permitir somente se as regras fortes
  de similaridade forem satisfeitas; registrar a redução para auditoria.

## Testes e critérios de aceitação

- Teste em que duas vozes claramente diferentes permanecem separadas.
- Teste em que dois rótulos da mesma voz, com evidência forte, são unidos.
- Teste de cadeia A–B–C em que A–B e B–C parecem semelhantes, mas A–C não:
  os três não podem ser colapsados num único cluster por transitividade.
- Teste em que um fragmento curto sem confiança suficiente permanece separado.
- Teste em que um fragmento curto com confiança suficiente é absorvido e a
  decisão é registrada.
- Teste para rótulo sem embedding e embedding inválido.
- Teste de regressão com vários rótulos que confirme que confiança insuficiente
  não resulta em uma única pessoa.
- Executar a suíte documentada do projeto após a implementação.

## Decisões e trade-offs

- Priorizar não fundir pessoas diferentes, aceitando que alguns rótulos
  duplicados possam permanecer para revisão.
- Não usar contagem mínima ou máxima de falantes como substituto da evidência
  de identidade.
- Preferir decisões explicáveis e auditáveis a uma fusão mais agressiva.
