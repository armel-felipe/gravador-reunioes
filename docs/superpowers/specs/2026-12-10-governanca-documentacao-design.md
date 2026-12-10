# Design: Governança da documentação do produto

## Objetivo

Garantir que toda melhoria, correção de bug ou troca de ferramenta que altere
o produto mantenha sincronizados `AGENTS.md`, `mapa.md`, `README.md` e
`ROADMAP.md`.

O `ROADMAP.md` será tratado como histórico permanente da evolução do produto,
e não apenas como uma lista de tarefas futuras.

## Regra operacional

O `AGENTS.md` receberá uma seção de governança documental com este fluxo:

1. Identificar o impacto documental antes de concluir a alteração.
2. Atualizar `mapa.md` com a estrutura técnica, scripts, skills, ferramentas
   ou fluxos afetados.
3. Atualizar `README.md` com mudanças visíveis para instalação, configuração,
   operação ou comportamento.
4. Registrar a mudança no `ROADMAP.md` com ID único, data, status, motivo,
   implementação e validação.
5. Verificar a coerência entre os quatro arquivos antes de declarar a tarefa
   concluída.

Alterações puramente internas, sem efeito no produto ou na forma de operá-lo,
podem ser registradas somente no histórico do `ROADMAP.md` quando houver valor
de rastreabilidade.

## Alterações documentais desta tarefa

- `AGENTS.md`: passa a tornar obrigatória a atualização documental.
- `mapa.md`: passa a descrever a governança dos documentos e suas
  responsabilidades.
- `README.md`: passa a orientar onde consultar e como manter a documentação.
- `ROADMAP.md`: recebe a tarefa desta mudança como um novo registro concluído,
  preservando o histórico existente.

## Critérios de aceite

- A regra é explícita e acionável por futuros agentes.
- Os três documentos solicitados apontam para responsabilidades consistentes.
- O roadmap identifica esta própria mudança e permanece organizado como
  histórico de evolução.
- Nenhuma alteração de código, configuração, material gerado ou trabalho
  existente do workspace é sobrescrita.
