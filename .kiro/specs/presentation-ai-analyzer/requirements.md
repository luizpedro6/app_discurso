# Requirements Document

## Introduction

O **Presentation AI Analyzer** é um aplicativo que utiliza inteligência artificial para analisar apresentações e discursos de pessoas a partir de arquivos de mídia enviados pelo usuário. O sistema aceita vídeos ou arquivos de áudio e fornece feedback detalhado e personalizado sobre até quatro dimensões: postura corporal (disponível apenas para vídeo), discurso e oratória, erros de linguagem (gramática, vocabulário e vícios de linguagem) e conteúdo da apresentação. Ao final da análise, o app sugere formas concretas de aperfeiçoamento para cada dimensão avaliada.

## Glossary

- **Sistema**: O Presentation AI Analyzer como um todo.
- **Usuário**: Pessoa que faz upload do arquivo de mídia para análise.
- **Arquivo_de_Midia**: Arquivo enviado pelo Usuário contendo a apresentação ou discurso a ser analisado; pode ser um Vídeo ou um arquivo de áudio.
- **Vídeo**: Arquivo de mídia com trilha visual e de áudio enviado pelo Usuário, nos formatos MP4, MOV, AVI ou WebM.
- **Modo_Audio**: Modalidade de análise ativada quando o Usuário envia exclusivamente um arquivo de áudio, sem trilha visual, nos formatos MP3, WAV, M4A ou AAC.
- **Analisador_de_Postura**: Módulo de IA responsável por detectar e avaliar a postura corporal do apresentador no Vídeo.
- **Analisador_de_Discurso**: Módulo de IA responsável por avaliar aspectos de oratória, como ritmo, entonação, pausas e clareza da fala.
- **Analisador_de_Linguagem**: Módulo de IA responsável por identificar erros gramaticais, vocabulário inadequado e vícios de linguagem na transcrição do Arquivo_de_Midia.
- **Analisador_de_Conteudo**: Módulo de IA responsável por avaliar a estrutura, coerência e relevância do conteúdo apresentado.
- **Transcricao**: Texto gerado automaticamente a partir do áudio do Arquivo_de_Midia.
- **Relatorio**: Documento estruturado contendo os resultados da análise e as recomendações de melhoria.
- **Pontuacao**: Valor numérico inteiro de 0 a 100 atribuído a cada dimensão de análise.
- **Feedback**: Conjunto de observações e recomendações personalizadas geradas pelo Sistema para cada dimensão avaliada.

## Requirements

### Requirement 1: Upload de Mídia

**User Story:** Como Usuário, quero fazer upload de um vídeo ou arquivo de áudio da minha apresentação, para que o Sistema possa analisá-lo.

#### Acceptance Criteria

1. THE Sistema SHALL aceitar upload de arquivos de vídeo nos formatos MP4, MOV, AVI e WebM.
2. THE Sistema SHALL aceitar arquivos de vídeo com tamanho máximo de 2 GB.
3. THE Sistema SHALL aceitar arquivos de áudio nos formatos MP3, WAV, M4A e AAC.
4. THE Sistema SHALL aceitar arquivos de áudio com tamanho máximo de 500 MB.
5. THE Sistema SHALL aceitar Arquivos_de_Midia com duração entre 30 segundos e 60 minutos, independentemente do tipo (vídeo ou áudio).
6. THE Sistema SHALL permitir que o Usuário escolha entre enviar um Vídeo ou um arquivo de áudio antes de iniciar o upload.
7. WHEN o Usuário seleciona um arquivo de vídeo válido, THE Sistema SHALL exibir uma barra de progresso indicando o percentual de upload concluído.
8. WHEN o Usuário seleciona um arquivo de áudio válido, THE Sistema SHALL exibir uma barra de progresso indicando o percentual de upload concluído.
9. IF o arquivo enviado não estiver em um formato suportado, THEN THE Sistema SHALL exibir uma mensagem de erro descrevendo os formatos aceitos para o tipo de mídia selecionado.
10. IF o arquivo enviado exceder o tamanho máximo permitido para o tipo de mídia selecionado, THEN THE Sistema SHALL exibir uma mensagem de erro informando o limite correspondente (2 GB para vídeo ou 500 MB para áudio).
11. IF o Arquivo_de_Midia tiver duração inferior a 30 segundos, THEN THE Sistema SHALL exibir uma mensagem de erro informando a duração mínima exigida.
12. IF o Arquivo_de_Midia tiver duração superior a 60 minutos, THEN THE Sistema SHALL exibir uma mensagem de erro informando a duração máxima permitida.
13. IF o upload for interrompido por falha de conexão, THEN THE Sistema SHALL exibir uma mensagem de erro, descartar o upload parcial e oferecer a opção de tentar novamente, com no máximo 3 tentativas automáticas.

---

### Requirement 2: Análise de Postura Corporal

**User Story:** Como Usuário, quero que o Sistema analise minha postura corporal durante a apresentação, para que eu possa identificar e corrigir problemas posturais.

#### Acceptance Criteria

1. WHEN o processamento do Vídeo é iniciado, THE Analisador_de_Postura SHALL detectar a posição do corpo do apresentador em cada segmento de 5 segundos do Vídeo.
2. WHEN a detecção de postura é executada, THE Analisador_de_Postura SHALL avaliar os seguintes aspectos: alinhamento da coluna, posição dos ombros, movimentação das mãos e contato visual com a câmera.
3. WHEN a análise de postura é concluída, THE Analisador_de_Postura SHALL atribuir uma Pontuacao inteira de 0 a 100 para a dimensão de postura corporal.
4. WHEN um problema postural é detectado em um segmento, THE Analisador_de_Postura SHALL registrar o timestamp correspondente no formato HH:MM:SS.
5. WHEN a análise de postura é concluída, THE Analisador_de_Postura SHALL gerar Feedback com entre 3 e 5 recomendações específicas de melhoria, onde cada recomendação referencia o timestamp detectado e nomeia o aspecto postural afetado.
6. IF o apresentador não estiver visível em mais de 50% dos frames do Vídeo, THEN THE Analisador_de_Postura SHALL registrar no Relatorio que a análise de postura foi parcial, indicar o percentual de frames analisados e calcular a Pontuacao excluindo os frames não analisados do denominador.
7. IF o Arquivo_de_Midia enviado for apenas áudio (Modo_Audio), THEN THE Analisador_de_Postura SHALL omitir a análise de postura e registrar no Relatorio que a análise de postura não está disponível para arquivos de áudio.

---

### Requirement 3: Análise de Discurso e Oratória

**User Story:** Como Usuário, quero que o Sistema avalie meu discurso e oratória, para que eu possa melhorar minha comunicação verbal.

#### Acceptance Criteria

1. WHEN o processamento do Vídeo é iniciado, THE Analisador_de_Discurso SHALL extrair o áudio do Vídeo e analisar os seguintes aspectos: ritmo de fala (palavras por minuto), variação de entonação, uso de pausas e volume da voz.
2. WHEN a extração de áudio é concluída, THE Analisador_de_Discurso SHALL calcular a velocidade média de fala em palavras por minuto e classificá-la como lenta (abaixo de 100 ppm), adequada (entre 100 e 160 ppm) ou rápida (acima de 160 ppm).
3. WHEN a análise de pausas é executada, THE Analisador_de_Discurso SHALL identificar pausas com duração superior a 3 segundos e registrar os timestamps correspondentes.
4. WHEN a análise de discurso é concluída, THE Analisador_de_Discurso SHALL atribuir uma Pontuacao inteira de 0 a 100 para a dimensão de discurso e oratória, composta por 4 subdimensões de 25 pontos cada (ritmo, entonação, pausas e volume).
5. WHEN a análise de discurso é concluída, THE Analisador_de_Discurso SHALL gerar Feedback com entre 3 e 5 recomendações específicas de melhoria, onde cada recomendação referencia o problema identificado e uma ação corretiva concreta.
6. IF o áudio do Vídeo tiver qualidade insuficiente para análise (relação sinal-ruído abaixo de 10 dB), THEN THE Analisador_de_Discurso SHALL registrar no Relatorio que a análise de discurso foi prejudicada pela qualidade do áudio e omitir a Pontuacao da dimensão.
7. IF o Vídeo não possuir trilha de áudio, THEN THE Analisador_de_Discurso SHALL registrar no Relatorio a ausência de áudio e omitir a Pontuacao da dimensão de discurso.

---

### Requirement 4: Análise de Erros de Linguagem

**User Story:** Como Usuário, quero que o Sistema identifique erros gramaticais, vocabulário inadequado e vícios de linguagem no meu discurso, para que eu possa aprimorar minha expressão verbal.

#### Acceptance Criteria

1. WHEN o processamento do Vídeo é iniciado, THE Analisador_de_Linguagem SHALL gerar a Transcricao completa do áudio do Vídeo com precisão mínima de 85%.
2. THE Analisador_de_Linguagem SHALL identificar erros gramaticais na Transcricao, incluindo concordância verbal, concordância nominal e regência.
3. THE Analisador_de_Linguagem SHALL identificar vícios de linguagem na Transcricao, incluindo palavras de preenchimento (como "né", "tipo", "então", "basicamente") e repetições excessivas de termos.
4. THE Analisador_de_Linguagem SHALL contabilizar a frequência de cada vício de linguagem identificado e registrar os timestamps correspondentes na Transcricao.
5. THE Analisador_de_Linguagem SHALL atribuir uma Pontuacao de 0 a 100 para a dimensão de linguagem.
6. WHEN a análise de linguagem é concluída, THE Analisador_de_Linguagem SHALL gerar Feedback com entre 3 e 5 recomendações específicas de melhoria, incluindo sugestões de substituição para os vícios de linguagem identificados.
7. THE Sistema SHALL exibir a Transcricao completa no Relatorio, com os erros e vícios de linguagem destacados visualmente.
8. IF o idioma detectado no áudio não for suportado pelo Sistema, THEN THE Analisador_de_Linguagem SHALL registrar no Relatorio o idioma detectado e informar que a análise de linguagem não está disponível para esse idioma.
9. IF a Transcricao gerada tiver menos de 50 palavras, THEN THE Analisador_de_Linguagem SHALL registrar no Relatorio que o conteúdo de fala foi insuficiente para análise completa de linguagem.

---

### Requirement 5: Análise de Conteúdo da Apresentação

**User Story:** Como Usuário, quero que o Sistema avalie o conteúdo da minha apresentação, para que eu possa melhorar a estrutura e a clareza das minhas ideias.

#### Acceptance Criteria

1. WHEN a Transcricao é gerada, THE Analisador_de_Conteudo SHALL avaliar a estrutura da apresentação identificando a presença de introdução, desenvolvimento e conclusão.
2. WHEN a análise estrutural é concluída, THE Analisador_de_Conteudo SHALL avaliar a coerência temática da apresentação, verificando se os tópicos abordados são consistentes com o tema principal identificado.
3. WHEN a análise de coerência é concluída, THE Analisador_de_Conteudo SHALL avaliar a clareza das ideias, identificando trechos com argumentação incompleta ou transições abruptas entre tópicos.
4. WHEN a análise de conteúdo é concluída, THE Analisador_de_Conteudo SHALL atribuir uma Pontuacao inteira de 0 a 100 para a dimensão de conteúdo.
5. WHEN a análise de conteúdo é concluída, THE Analisador_de_Conteudo SHALL gerar Feedback com entre 3 e 5 recomendações específicas de melhoria para a estrutura e clareza do conteúdo.
6. WHERE o Usuário informar o tema ou objetivo da apresentação antes do upload, THE Analisador_de_Conteudo SHALL utilizar essa informação para contextualizar a avaliação de coerência temática.
7. IF a Transcricao for insuficiente para identificar estrutura narrativa (menos de 3 segmentos temáticos distintos), THEN THE Analisador_de_Conteudo SHALL registrar no Relatorio que a análise estrutural foi inconclusiva.

---

### Requirement 6: Geração do Relatório de Feedback

**User Story:** Como Usuário, quero receber um relatório completo e personalizado com os resultados da análise, para que eu possa entender meus pontos fortes e as áreas que preciso melhorar.

#### Acceptance Criteria

1. WHEN todas as análises são concluídas, THE Sistema SHALL gerar o Relatorio consolidando os resultados das quatro dimensões analisadas.
2. THE Relatorio SHALL exibir a Pontuacao individual de cada dimensão analisada e uma Pontuacao geral calculada como a média ponderada das dimensões disponíveis; WHEN o Arquivo_de_Midia for processado em Modo_Audio, THE Relatorio SHALL calcular a Pontuacao geral utilizando apenas as 3 dimensões disponíveis (discurso, linguagem e conteúdo), excluindo a dimensão de postura corporal.
3. THE Relatorio SHALL apresentar o Feedback de cada dimensão de forma organizada, com seções distintas para cada área de análise.
4. THE Relatorio SHALL incluir um resumo executivo destacando os 3 principais pontos fortes e as 3 principais áreas de melhoria identificadas na apresentação.
5. THE Sistema SHALL disponibilizar o Relatorio para visualização em até 10 minutos após a conclusão do upload do Vídeo.
6. THE Sistema SHALL permitir que o Usuário exporte o Relatorio nos formatos PDF e JSON.
7. IF a geração do Relatorio falhar por erro interno, THEN THE Sistema SHALL notificar o Usuário por e-mail em até 5 minutos e oferecer a opção de reprocessar o Vídeo sem custo adicional.
8. IF uma ou mais dimensões não puderem ser analisadas, THEN THE Relatorio SHALL calcular a Pontuacao geral apenas com as dimensões disponíveis e indicar claramente quais dimensões foram omitidas.
9. WHEN o Arquivo_de_Midia for processado em Modo_Audio, THE Relatorio SHALL indicar claramente que a análise foi realizada em Modo_Audio e que a dimensão de postura corporal não foi avaliada.

---

### Requirement 7: Histórico de Análises

**User Story:** Como Usuário, quero acessar o histórico das minhas análises anteriores, para que eu possa acompanhar minha evolução ao longo do tempo.

#### Acceptance Criteria

1. THE Sistema SHALL armazenar todos os Relatorios gerados associados à conta do Usuário.
2. WHEN o Usuário acessa a tela de histórico, THE Sistema SHALL exibir as análises em ordem cronológica decrescente, com data, tipo de mídia (vídeo ou áudio), título do Arquivo_de_Midia e Pontuacao geral de cada análise.
3. WHEN o Usuário seleciona uma análise no histórico, THE Sistema SHALL exibir o Relatorio completo correspondente.
4. WHEN o Usuário possui 2 ou mais análises, THE Sistema SHALL exibir um gráfico de evolução temporal das Pontuacoes por dimensão.
5. IF o Usuário possuir menos de 2 análises, THEN THE Sistema SHALL exibir uma mensagem informando que o gráfico de evolução estará disponível após a segunda análise.
6. THE Sistema SHALL manter o histórico de análises disponível por no mínimo 12 meses a partir da data de cada análise.
7. WHEN o Usuário solicita a exclusão de uma análise do histórico, THE Sistema SHALL remover permanentemente o Relatorio e o Vídeo associado em até 24 horas.
8. IF a exclusão de uma análise falhar por erro interno, THEN THE Sistema SHALL notificar o Usuário e oferecer a opção de tentar novamente.
9. WHEN o Usuário acessa o histórico sem nenhuma análise registrada, THE Sistema SHALL exibir uma mensagem de estado vazio orientando o Usuário a fazer o upload do primeiro vídeo.

---

### Requirement 8: Segurança e Privacidade dos Dados

**User Story:** Como Usuário, quero que meus vídeos e dados pessoais sejam tratados com segurança e privacidade, para que eu tenha confiança em utilizar o Sistema.

#### Acceptance Criteria

1. THE Sistema SHALL transmitir todos os dados entre o cliente e o servidor utilizando criptografia TLS 1.2 ou superior.
2. THE Sistema SHALL armazenar os Vídeos e Relatorios em repositório com criptografia em repouso utilizando AES-256.
3. THE Sistema SHALL processar os Vídeos exclusivamente nos servidores do Sistema, sem compartilhamento com serviços de terceiros, salvo mediante consentimento explícito e prévio do Usuário registrado no Sistema.
4. WHEN o Usuário solicita a exclusão da conta, THE Sistema SHALL remover permanentemente todos os Vídeos, Relatorios, backups e cópias de recuperação associados em até 30 dias.
5. THE Sistema SHALL exigir autenticação do Usuário para acesso a qualquer Vídeo ou Relatorio armazenado.
6. IF uma tentativa de acesso não autorizado a dados de outro Usuário for detectada, THEN THE Sistema SHALL bloquear a requisição, registrar o evento de segurança e notificar o Usuário afetado em até 24 horas.
