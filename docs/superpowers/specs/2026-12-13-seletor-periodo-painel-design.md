# Seletor único de período do painel

## Intenção

Simplificar os filtros de data do painel, reunindo o intervalo personalizado e os períodos relativos em um único seletor.

## Abordagens consideradas

- **Popover próprio com atalhos e intervalo personalizado (escolhida):** mantém a barra do painel compacta e permite escolher “Últimos X” ou datas De/Até no mesmo controle, sem dependências adicionais.
- **Dois campos De/Até mais um seletor de atalhos:** simples de implementar, mas mantém os controles separados e não atende ao pedido de escolher tudo na mesma janela.
- **Biblioteca externa de calendário:** pode oferecer um calendário de intervalo polido, mas adiciona uma dependência para uma interação que pode ser construída com os controles nativos já usados pelo projeto.

## Comportamento

- Substituir os campos De/Até sempre visíveis por um controle **Período** que abre um popover acessível por teclado.
- No popover, oferecer **Últimos [X] [dias/semanas/meses]** e um botão para aplicar.
- Dias e semanas são intervalos inclusivos até hoje: X dias cobrem X datas; X semanas cobrem 7 × X datas.
- Meses usam subtração de meses de calendário até hoje; quando o dia não existe no mês de destino, usar o último dia daquele mês.
- Oferecer no mesmo popover um intervalo personalizado inclusivo, com campos De e Até e botão para aplicar. Qualquer extremo pode ficar em branco.
- Resumir a seleção aplicada no botão Período; **Todo o período** limpa os limites.
- Selecionar ou aplicar um período atualiza os jobs sem chamada nova à API, sem persistir a escolha entre sessões. O seletor de status permanece separado e combinado com período usando a lógica existente.
- Intervalo invertido continua sem retornar eventos.
- O painel segue sem novas dependências, responsivo e coerente com o tema atual.

## Fora de escopo

- Mudar a API, o polling ou a lógica de status.
- Salvar o filtro no navegador ou no servidor.
- Adicionar uma biblioteca externa de calendário.

## Validação

Testar os cálculos inclusivos de dias/semanas, subtração de mês com ajuste de fim de mês, entradas inválidas, integração do intervalo com `filterJobs`, contrato HTML e a responsividade do popover. Atualizar `README.md`, `mapa.md` e `ROADMAP.md`; rodar as suítes Python e Node documentadas.
