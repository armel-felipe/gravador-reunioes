# Design — Copiar nome da pasta do evento

## Intenção

Facilitar o uso do identificador exato de um evento fora do painel, sem precisar selecionar manualmente o texto mostrado em **Detalhes do job**.

## Escopo

- Adicionar um botão quadrado com o ícone usual de copiar (dois quadrados sobrepostos) junto ao nome literal da pasta, dentro de **Detalhes do job**.
- Copiar exatamente o nome da pasta para a área de transferência.
- Exibir confirmação acessível quando copiar e aviso acessível se a área de transferência falhar.
- Disponibilizar a ação em cartões com job e em eventos pendentes sem job.

Não copiar transcrição/notas, caminho absoluto, ID do job ou metadados adicionais. Não alterar a API nem o fluxo de processamento.

## Abordagens

1. **Botão compacto ao lado do nome nos detalhes (escolhida):** contextual, evita poluir todos os cartões e cobre também eventos pendentes.
2. **Botão sempre visível no cartão:** mais fácil de encontrar, mas adiciona controles permanentes em todas as colunas.

## Comportamento e restrições

- Usar a API de clipboard do navegador para copiar o valor original `eventName`, sem formatar ou alterar underscores.
- O controle será um botão real, com rótulo acessível “Copiar nome da pasta do evento”; o ícone não será a única informação para tecnologias assistivas.
- O resultado será anunciado sem deslocar o foco. Falha de permissão/clipboard deve ser comunicada e não apresentada como sucesso.
- Manter compatibilidade com renderizações por polling e com o layout responsivo existente.

## Validação

Testes Node do painel devem verificar a presença do botão em eventos com e sem job, o conteúdo exato enviado ao clipboard e os estados de sucesso/falha. Executar também a suíte documentada do painel e atualizar `README.md`, `mapa.md` e `ROADMAP.md`.
