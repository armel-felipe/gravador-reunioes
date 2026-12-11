# Design: painel local de jobs em tempo real

**Data:** 2026-12-11  
**Status:** proposta para aprovação

## Intenção

Permitir que o usuário acompanhe o processamento de gravações sem pedir
repetidamente o comando `status` no chat. O painel será uma página HTML local,
atualizada automaticamente, mostrando o estado atual dos jobs e de cada evento.

## Abordagens consideradas

1. **Integrar ao FastAPI existente — escolhida**
   - Servir `GET /painel` pelo servidor local já existente em
     `127.0.0.1:8765`.
   - Expor uma API local de leitura dos manifestos de jobs.
   - O HTML consulta a API a cada 2–3 segundos.
   - Vantagem: nenhum segundo processo, porta ou instalação.
   - Limitação: o painel depende do servidor local estar ligado.

2. **Servidor separado para o painel**
   - Funcionaria mesmo com o servidor de captura desligado.
   - Exigiria outro job `launchd`, outra porta e ciclo de vida adicional.

3. **HTML estático**
   - Teria menos infraestrutura, mas não ofereceria acompanhamento realmente
     automático e exigiria recarregamento ou execução manual de script.

## Escopo da primeira versão

- Rota local `http://127.0.0.1:8765/painel`.
- API local somente de leitura para listar jobs recentes.
- Atualização automática sem recarregar a página.
- Cards ou linhas mostrando:
  - evento e job ID;
  - estado geral: `queued`, `running`, `awaiting_speaker_review`,
    `completed`, `failed` ou `interrupted`;
  - etapa atual e etapas concluídas;
  - horário da última atualização;
  - erro, quando houver;
  - link para transcrição e notas quando o job terminar.
- Estado vazio quando não houver jobs.
- Indicação visual de indisponibilidade quando a API não responder.
- A página não inicia, retoma ou cancela jobs na primeira versão; o controle
  continua sendo feito pelo agente/CLI.

## Fora do escopo

- Autenticação externa ou acesso pela rede.
- Banco de dados novo.
- WebSocket/SSE na primeira versão; polling curto é suficiente para o volume
  atual e reduz a complexidade.
- Reprodução de áudio ou edição das notas pelo painel.
- Mudança no pipeline de Whisper, diarização ou geração de notas.

## Restrições e segurança

- O servidor continua escutando somente em `127.0.0.1`.
- O painel deve ler os manifestos já persistidos em
  `99_material/.processamento/jobs/`, sem expor tokens ou `.env`.
- A implementação não pode bloquear nem alterar o WebSocket de captura.
- O painel deve tolerar manifestos incompletos, jobs antigos e arquivos
  temporariamente sendo escritos pelo worker.

## Critérios de aceitação

1. Abrir `/painel` exibe o job pendente atual sem executar comando no chat.
2. Uma mudança de estado aparece no máximo no intervalo de uma atualização,
   sem recarga manual.
3. Jobs aguardando revisão de falantes ficam claramente diferenciados.
4. Jobs concluídos exibem links válidos para transcrição e notas.
5. Falhas exibem uma mensagem legível e não quebram os demais cards.
6. A ausência do servidor ou de jobs produz um estado compreensível.
7. Os testes existentes continuam passando e há cobertura para a API de
   listagem e para os estados principais da interface.

## Decisões deixadas ao implementador

- Organização exata dos arquivos estáticos do painel.
- Formato final do JSON da API, desde que permaneça local e estável.
- Biblioteca ou ausência de biblioteca no frontend; preferir HTML/CSS/JS
  nativos para evitar novas dependências.

## Decisões de implementação após builder check

- A API reutilizará a mesma reconciliação do CLI: jobs `queued` ou `running`
  cujo worker não esteja registrado no `launchd` aparecerão como
  `interrupted`.
- A lista seguirá o comportamento atual do CLI: no máximo 20 jobs, com os
  ativos primeiro e os demais ordenados por criação mais recente.
- Transcrições e notas concluídas serão abertas por rotas locais de leitura,
  com caminhos validados contra o diretório do evento; o painel não emitirá
  links arbitrários de arquivos.
- O estado `completed_with_errors` será preservado na API e exibido como
  concluído com aviso.
- Manifestos inválidos ou temporariamente ilegíveis serão isolados: o painel
  continuará exibindo os demais jobs e mostrará um aviso de dados incompletos.
