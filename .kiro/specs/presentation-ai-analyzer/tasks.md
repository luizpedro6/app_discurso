# Implementation Plan: Presentation AI Analyzer

## Overview

Plano de implementação incremental do Presentation AI Analyzer. O sistema é construído em Python (FastAPI + Celery + PostgreSQL + Redis + S3-compatible storage) com analisadores de IA independentes para postura (MediaPipe), discurso (librosa + pyannote), linguagem (Whisper + LLM) e conteúdo (LLM). Cada tarefa referencia os requisitos que satisfaz e constrói sobre as anteriores, garantindo que nenhum código fique órfão.

## Tasks

- [ ] 1. Setup do projeto e infraestrutura base
  - Criar estrutura de diretórios: `app/`, `app/api/`, `app/analyzers/`, `app/workers/`, `app/models/`, `app/schemas/`, `tests/unit/`, `tests/integration/`, `tests/property/`
  - Criar `pyproject.toml` com dependências de produção e de teste (FastAPI, Celery, SQLAlchemy, alembic, redis, boto3, mediapipe, librosa, pyannote.audio, openai-whisper, hypothesis, pytest, pytest-asyncio, pytest-cov, factory-boy, respx, locust)
  - Criar `docker-compose.yml` com serviços: `api`, `worker`, `postgres`, `redis`, `minio` (S3-compatible)
  - Criar `app/config.py` com `Settings` (pydantic-settings) lendo variáveis de ambiente: DATABASE_URL, REDIS_URL, S3_BUCKET, S3_ENDPOINT, SECRET_KEY, EMAIL_*
  - Criar `app/database.py` com engine SQLAlchemy assíncrono e `get_db` dependency
  - Criar `app/celery_app.py` configurando Celery com broker Redis e backend Redis
  - _Requirements: 8.1, 8.2_


- [x] 2. Modelos de dados e migrações
  - [x] 2.1 Criar modelos SQLAlchemy em `app/models/`
    - Implementar `User` (id UUID, email, hashed_password, created_at, deletion_requested_at)
    - Implementar `Analysis` (id UUID, user_id FK, media_type enum, original_filename, storage_key, topic, duration_seconds, status enum, created_at, completed_at, error_message)
    - Implementar `Report` (id UUID, analysis_id FK, overall_score, posture_score, speech_score, language_score, content_score, executive_summary JSON, posture_result JSON, speech_result JSON, language_result JSON, content_result JSON, transcription, omitted_dimensions, created_at, expires_at)
    - _Requirements: 7.1, 7.6, 8.2_

  - [x] 2.2 Criar schemas Pydantic em `app/schemas/`
    - Schemas de request/response para `Analysis`, `Report`, `User`
    - Schemas para `PostureResult`, `SpeechResult`, `LanguageResult`, `ContentResult` conforme JSON schemas do design
    - _Requirements: 6.1, 6.2, 6.3_

  - [x] 2.3 Criar migrações Alembic
    - Inicializar Alembic (`alembic init`)
    - Gerar migração inicial com as três tabelas
    - Configurar `env.py` para usar `DATABASE_URL` do `Settings`
    - _Requirements: 7.1, 7.6_


- [x] 3. Autenticação de usuários
  - [x] 3.1 Implementar serviço de autenticação em `app/services/auth_service.py`
    - Funções: `hash_password`, `verify_password` (bcrypt), `create_access_token` (JWT), `decode_access_token`
    - Dependency `get_current_user` que valida JWT e retorna o `User` autenticado
    - _Requirements: 8.5_

  - [x] 3.2 Implementar endpoints de autenticação em `app/api/auth.py`
    - `POST /auth/register` — cria usuário, valida e-mail único, retorna token JWT
    - `POST /auth/login` — valida credenciais, retorna token JWT
    - `POST /auth/logout` — invalida token (blacklist no Redis)
    - `DELETE /auth/account` — marca `deletion_requested_at`, agenda tarefa Celery para exclusão completa em até 30 dias
    - _Requirements: 8.4, 8.5_

  - [ ]* 3.3 Escrever testes unitários para autenticação
    - Testar hash/verify de senha, geração e decodificação de JWT
    - Testar registro com e-mail duplicado, login com senha errada
    - Testar que `DELETE /auth/account` agenda a exclusão corretamente
    - _Requirements: 8.4, 8.5_


- [x] 4. Upload Validator e endpoint de upload
  - [x] 4.1 Implementar `UploadValidator` em `app/validators/upload_validator.py`
    - Constantes: `ALLOWED_VIDEO_FORMATS`, `ALLOWED_AUDIO_FORMATS`, `MAX_VIDEO_SIZE_BYTES` (2 GB), `MAX_AUDIO_SIZE_BYTES` (500 MB), `MIN_DURATION_SECONDS` (30), `MAX_DURATION_SECONDS` (3600)
    - Método `validate(file, media_type) -> ValidationResult` verificando formato e tamanho
    - Método `probe_duration(file_path) -> float` usando `ffprobe` via subprocess
    - Retornar `ValidationResult(is_valid=False, error_message=...)` para entradas inválidas
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.9, 1.10, 1.11, 1.12_

  - [ ]* 4.2 Escrever testes unitários para `UploadValidator`
    - Testar rejeição de formatos não suportados (vídeo e áudio)
    - Testar rejeição de arquivos acima do limite de tamanho
    - Testar rejeição de duração < 30s e > 60min
    - Testar aceitação de arquivos válidos nos limites exatos
    - _Requirements: 1.9, 1.10, 1.11, 1.12_

  - [ ]* 4.3 Escrever property test para `UploadValidator` (Property 7)
    - **Property 7: Validação rejeita entradas inválidas de forma consistente**
    - Gerar com Hypothesis arquivos com formatos aleatórios fora do conjunto suportado e tamanhos acima dos limites; verificar que `validate()` sempre retorna `is_valid=False` com mensagem não-vazia
    - **Validates: Requirements 1.9, 1.10, 1.11, 1.12**

  - [x] 4.4 Implementar endpoint `POST /analyses` em `app/api/analyses.py`
    - Receber upload multipart com campo `file` e `media_type` (e opcionalmente `topic`)
    - Chamar `UploadValidator.validate()` e retornar HTTP 422/413 em caso de erro
    - Salvar arquivo no object storage (S3) via `app/services/storage_service.py`
    - Persistir `Analysis` no banco com status `"pending"`
    - Enfileirar job Celery `orchestrate_analysis`
    - Retornar HTTP 202 com `analysis_id`
    - Implementar retry automático no cliente (até 3 tentativas com backoff exponencial) documentado no schema de resposta
    - _Requirements: 1.6, 1.7, 1.8, 1.13, 8.1, 8.5_


- [ ] 5. Orchestrator Worker e pipeline assíncrono
  - [x] 5.1 Implementar `orchestrate_analysis` em `app/workers/orchestrator.py`
    - Celery task que recebe `analysis_id` e `media_type`
    - Baixa o arquivo do S3 para diretório temporário
    - Para vídeo: dispara em paralelo `PostureWorker`, `SpeechWorker`, `LanguageWorker`, `ContentWorker` via `group()`
    - Para áudio: dispara `SpeechWorker`, `LanguageWorker`, `ContentWorker`
    - Aguarda conclusão com `chord` e chama `ReportWorker` como callback
    - Trata `SoftTimeLimitExceeded` por dimensão, marcando-a como `"timed_out"` sem cancelar as demais
    - Configura `soft_time_limit=540`, `time_limit=600` em cada worker
    - _Requirements: 6.5, 6.7_

  - [~] 5.2 Implementar job de monitoramento `check_stale_analyses` em `app/workers/monitor.py`
    - Celery Beat task periódica (a cada 5 min) que busca análises com status `"processing"` há mais de 12 minutos
    - Marca essas análises como `"failed"` e envia notificação por e-mail
    - _Requirements: 6.7_

  - [ ]* 5.3 Escrever testes unitários para o Orchestrator
    - Testar que para `media_type="audio"` o `PostureWorker` não é disparado
    - Testar tratamento de `SoftTimeLimitExceeded` em um worker individual
    - Testar que análises com todos os workers falhando resultam em status `"failed"`
    - _Requirements: 2.7, 6.5, 6.7_


- [ ] 6. Analisador de Postura (MediaPipe)
  - [~] 6.1 Implementar `PostureAnalyzer` em `app/analyzers/posture_analyzer.py`
    - `_extract_frames(video_path, interval_sec=5)` — extrai frames a cada 5s via OpenCV
    - `_detect_landmarks(frame)` — usa MediaPipe Pose para detectar 33 landmarks; retorna `None` se não detectado
    - `_evaluate_alignment(landmarks)`, `_evaluate_shoulders(landmarks)`, `_evaluate_hands(landmarks)`, `_evaluate_eye_contact(landmarks)` — retornam `DimensionScore` (0–25 cada)
    - `_compute_score(scores, visible_ratio)` — calcula pontuação inteira [0, 100]; se `visible_ratio < 0.5`, registra análise parcial
    - `_generate_feedback(issues)` — retorna lista de 3–5 `Recommendation` com timestamp e aspecto
    - `analyze(video_path)` — orquestra tudo e retorna `PostureResult`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [ ]* 6.2 Escrever testes unitários para `PostureAnalyzer`
    - Testar `_compute_score` com `visible_ratio < 0.5` (análise parcial)
    - Testar `_generate_feedback` com 0 issues (deve gerar 3 recomendações genéricas) e com 10 issues (deve gerar no máximo 5)
    - Testar que `analyze()` retorna `PostureResult` com `posture_score=None` quando `media_type="audio"` (via mock)
    - _Requirements: 2.3, 2.5, 2.6, 2.7_

  - [ ]* 6.3 Escrever property tests para `PostureAnalyzer` (Properties 1 e 4)
    - **Property 1: Score de dimensão sempre no intervalo [0, 100]**
    - Gerar com Hypothesis listas de `DimensionScore` e `visible_ratio` aleatórios; verificar que `_compute_score` retorna inteiro em [0, 100]
    - **Property 4: Feedback sempre contém entre 3 e 5 recomendações**
    - Gerar listas de `PostureIssue` de tamanho arbitrário; verificar que `_generate_feedback` retorna entre 3 e 5 itens
    - **Validates: Requirements 2.3, 2.5**


- [ ] 7. Analisador de Discurso (librosa + pyannote)
  - [~] 7.1 Implementar `SpeechAnalyzer` em `app/analyzers/speech_analyzer.py`
    - `_extract_audio(media_path)` — usa ffmpeg para extrair áudio de vídeo; retorna path do WAV temporário
    - `_check_audio_quality(audio, sr)` — calcula SNR em dB; retorna float
    - `_compute_speech_rate(audio, sr)` — calcula WPM via pyannote diarization + contagem de sílabas; classifica como lenta/adequada/rápida
    - `_analyze_intonation(audio, sr)` — analisa variação de pitch via librosa; retorna `IntonationScore` (0–25)
    - `_detect_long_pauses(audio, sr, threshold_sec=3.0)` — detecta silêncios > 3s; retorna lista de `Pause` com timestamp
    - `_analyze_volume(audio)` — analisa RMS; retorna `VolumeScore` (0–25)
    - `_compute_score(rhythm, intonation, pauses, volume)` — soma das 4 subdimensões (0–100)
    - `analyze(audio_path)` — orquestra e retorna `SpeechResult`; se SNR < 10 dB, omite score
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [ ]* 7.2 Escrever testes unitários para `SpeechAnalyzer`
    - Testar classificação de WPM: < 100 → lenta, 100–160 → adequada, > 160 → rápida
    - Testar `_detect_long_pauses` com áudio sintético contendo silêncio de 4s
    - Testar que SNR < 10 dB resulta em `speech_score=None` no resultado
    - Testar que vídeo sem trilha de áudio resulta em `speech_score=None`
    - _Requirements: 3.2, 3.3, 3.6, 3.7_

  - [ ]* 7.3 Escrever property tests para `SpeechAnalyzer` (Properties 1, 3 e 4)
    - **Property 1: Score de dimensão sempre no intervalo [0, 100]**
    - Gerar com Hypothesis valores inteiros aleatórios para rhythm, intonation, pauses, volume (0–25 cada); verificar que `_compute_score` retorna inteiro em [0, 100]
    - **Property 3: Timestamps sempre no formato HH:MM:SS e dentro da duração do arquivo**
    - Gerar pausas com timestamps aleatórios; verificar formato regex `^\d{2}:\d{2}:\d{2}$` e que valor em segundos ≤ duração do arquivo
    - **Property 4: Feedback sempre contém entre 3 e 5 recomendações**
    - **Validates: Requirements 3.3, 3.4, 3.5**


- [ ] 8. Analisador de Linguagem (Whisper + LLM)
  - [~] 8.1 Implementar `LanguageAnalyzer` em `app/analyzers/language_analyzer.py`
    - `transcribe(audio_path)` — usa Whisper large-v3 para gerar `Transcription` com texto, timestamps por palavra e idioma detectado
    - `_detect_grammar_errors(transcription)` — envia transcrição ao LLM com prompt estruturado; retorna lista de `GrammarError` (concordância verbal, nominal, regência)
    - `_detect_filler_words(transcription)` — detecta palavras de preenchimento ("né", "tipo", "então", "basicamente") e repetições excessivas; registra timestamps e frequência
    - `_compute_score(errors, fillers)` — calcula pontuação inteira [0, 100] penalizando por quantidade e severidade
    - `_generate_feedback(errors, fillers)` — retorna 3–5 `Recommendation` com sugestões de substituição
    - `analyze(audio_path)` — orquestra e retorna `LanguageResult`; se idioma não suportado, omite score; se < 50 palavras, registra aviso
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9_

  - [ ]* 8.2 Escrever testes unitários para `LanguageAnalyzer`
    - Testar `_detect_filler_words` com transcrição contendo "né" 20 vezes (deve registrar count=20 e timestamps)
    - Testar que idioma não suportado resulta em `language_score=None` e `detected_language` no resultado
    - Testar que transcrição com < 50 palavras registra aviso no resultado
    - Testar `_compute_score` com 0 erros (deve retornar 100) e com muitos erros (deve retornar ≥ 0)
    - _Requirements: 4.3, 4.4, 4.8, 4.9_

  - [ ]* 8.3 Escrever property tests para `LanguageAnalyzer` (Properties 1 e 4)
    - **Property 1: Score de dimensão sempre no intervalo [0, 100]**
    - Gerar com Hypothesis listas de `GrammarError` e `FillerWordOccurrence` de tamanho arbitrário; verificar que `_compute_score` retorna inteiro em [0, 100]
    - **Property 4: Feedback sempre contém entre 3 e 5 recomendações**
    - **Validates: Requirements 4.5, 4.6**


- [ ] 9. Analisador de Conteúdo (LLM)
  - [~] 9.1 Implementar `ContentAnalyzer` em `app/analyzers/content_analyzer.py`
    - `_identify_structure(text)` — usa LLM para identificar presença de introdução, desenvolvimento e conclusão; retorna `NarrativeStructure`
    - `_evaluate_coherence(text, topic)` — avalia coerência temática; usa `topic` quando fornecido pelo usuário; retorna `CoherenceScore` (0–100)
    - `_evaluate_clarity(text)` — identifica trechos com argumentação incompleta ou transições abruptas; retorna `ClarityScore` (0–100)
    - `_compute_score(structure, coherence, clarity)` — calcula pontuação inteira [0, 100] como média ponderada
    - `_generate_feedback(analysis)` — retorna 3–5 `Recommendation`
    - `analyze(transcription, topic=None)` — orquestra e retorna `ContentResult`; se < 3 segmentos temáticos, registra análise estrutural inconclusiva
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7_

  - [ ]* 9.2 Escrever testes unitários para `ContentAnalyzer`
    - Testar que `analyze()` com transcrição de < 3 segmentos temáticos registra `structural_analysis_inconclusive=True`
    - Testar que `topic` fornecido é passado ao LLM no prompt de coerência (via mock respx)
    - Testar `_compute_score` com valores extremos (todos 0, todos 100)
    - _Requirements: 5.4, 5.6, 5.7_

  - [ ]* 9.3 Escrever property tests para `ContentAnalyzer` (Properties 1 e 4)
    - **Property 1: Score de dimensão sempre no intervalo [0, 100]**
    - Gerar com Hypothesis valores aleatórios para `structure`, `coherence`, `clarity`; verificar que `_compute_score` retorna inteiro em [0, 100]
    - **Property 4: Feedback sempre contém entre 3 e 5 recomendações**
    - **Validates: Requirements 5.4, 5.5**

- [~] 10. Checkpoint — Analisadores individuais
  - Garantir que todos os testes unitários e de propriedade dos analisadores (tarefas 6–9) passam. Perguntar ao usuário se há ajustes antes de prosseguir.


- [ ] 11. Report Generator
  - [~] 11.1 Implementar `ReportGenerator` em `app/services/report_generator.py`
    - `_compute_overall_score(results)` — calcula média aritmética das dimensões com score não-nulo; arredonda para inteiro mais próximo; para `media_type="audio"` exclui postura automaticamente
    - `_build_executive_summary(results)` — identifica os 3 principais pontos fortes e 3 principais áreas de melhoria
    - `generate(analysis_id, results)` — consolida `PostureResult`, `SpeechResult`, `LanguageResult`, `ContentResult`; preenche `omitted_dimensions`; persiste `Report` no banco; se todos os workers falharam, não gera relatório e marca análise como `"failed"`
    - `export_pdf(report)` — renderiza relatório em PDF (usando WeasyPrint ou ReportLab); retorna bytes
    - `export_json(report)` — serializa relatório para dict JSON
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8, 6.9_

  - [ ]* 11.2 Escrever testes unitários para `ReportGenerator`
    - Testar `_compute_overall_score` com todas as dimensões presentes
    - Testar `_compute_overall_score` com postura ausente (Modo_Audio)
    - Testar `_compute_overall_score` com múltiplas dimensões omitidas
    - Testar que `generate()` com todos os workers falhados não persiste `Report` e retorna status `"failed"`
    - Testar `export_json` retorna dict com todas as chaves esperadas
    - _Requirements: 6.2, 6.7, 6.8_

  - [ ]* 11.3 Escrever property tests para `ReportGenerator` (Properties 2, 5 e 6)
    - **Property 2: Pontuação geral é a média ponderada das dimensões disponíveis**
    - Gerar com Hypothesis subconjuntos não-vazios de scores inteiros [0, 100]; verificar que `_compute_overall_score` retorna exatamente `round(mean(scores))`
    - **Property 5: Em Modo_Audio, postura nunca aparece no relatório**
    - Gerar análises com `media_type="audio"` e scores arbitrários; verificar que `posture_score=None` e postura não está nas dimensões analisadas
    - **Property 6: Relatório sempre contém pelo menos 1 dimensão analisada**
    - Verificar que `generate()` com ao menos 1 resultado válido produz relatório com `overall_score` não-nulo
    - **Validates: Requirements 6.2, 6.8, 2.7, 6.9, 6.1**


- [ ] 12. WebSocket para status em tempo real
  - [~] 12.1 Implementar WebSocket endpoint `WS /analyses/{id}/status` em `app/api/websocket.py`
    - Aceitar conexão autenticada (validar JWT no handshake via query param ou header)
    - Subscrever canal Redis Pub/Sub `analysis:{id}:status`
    - Publicar eventos de progresso a cada transição de status do worker (pending → processing → completed/failed)
    - Fechar conexão ao receber evento `completed` ou `failed`
    - _Requirements: 1.7, 1.8, 8.5_

  - [~] 12.2 Integrar publicação de eventos nos workers
    - Cada worker publica no canal Redis ao iniciar e ao concluir sua dimensão
    - `ReportWorker` publica evento final com `status="completed"` e `overall_score`
    - _Requirements: 6.5_

  - [ ]* 12.3 Escrever testes unitários para WebSocket
    - Testar que conexão sem JWT válido é recusada com código 4001
    - Testar que eventos de progresso são recebidos na ordem correta (mock Redis Pub/Sub)
    - _Requirements: 8.5_


- [ ] 13. API de histórico e gráfico de evolução
  - [~] 13.1 Implementar endpoints de histórico em `app/api/analyses.py`
    - `GET /analyses` — lista análises do usuário autenticado em ordem cronológica decrescente; retorna `id`, `created_at`, `media_type`, `original_filename`, `overall_score`, `status`; exibe mensagem de estado vazio quando sem análises
    - `GET /analyses/{id}` — retorna status ou relatório completo (quando `status="completed"`)
    - `DELETE /analyses/{id}` — marca análise para exclusão; agenda tarefa Celery para remover `Report` e arquivo S3 em até 24h
    - `GET /analyses/{id}/report/pdf` — chama `ReportGenerator.export_pdf()` e retorna bytes com `Content-Type: application/pdf`
    - `GET /analyses/{id}/report/json` — chama `ReportGenerator.export_json()` e retorna JSON
    - _Requirements: 7.1, 7.2, 7.3, 7.6, 7.7, 7.8, 7.9, 6.6, 8.5_

  - [~] 13.2 Implementar endpoint de gráfico de evolução
    - `GET /analyses/evolution` — retorna série temporal de pontuações por dimensão para o usuário autenticado
    - Se usuário tiver < 2 análises, retorna mensagem informando que o gráfico estará disponível após a segunda análise
    - _Requirements: 7.4, 7.5_

  - [ ]* 13.3 Escrever testes unitários para endpoints de histórico
    - Testar listagem com 0, 1 e N análises
    - Testar que `DELETE /analyses/{id}` de outro usuário retorna HTTP 403
    - Testar que `GET /analyses/evolution` com < 2 análises retorna mensagem correta
    - Testar exportação PDF e JSON retornam Content-Type correto
    - _Requirements: 7.2, 7.4, 7.5, 7.7, 8.5, 8.6_


- [ ] 14. Segurança e privacidade
  - [~] 14.1 Implementar controles de acesso e criptografia
    - Configurar TLS 1.2+ no servidor (nginx/uvicorn com certificado SSL)
    - Configurar criptografia AES-256 em repouso no bucket S3 (SSE-S3 ou SSE-KMS)
    - Adicionar middleware FastAPI que verifica `user_id` em todas as rotas de análise (impede acesso a dados de outro usuário)
    - Registrar evento de segurança no banco quando tentativa de acesso não autorizado é detectada; enviar notificação por e-mail ao usuário afetado em até 24h
    - _Requirements: 8.1, 8.2, 8.3, 8.5, 8.6_

  - [~] 14.2 Implementar tarefa de exclusão de conta
    - Celery task `delete_user_account(user_id)` que remove todos os arquivos S3, registros de `Report`, `Analysis` e `User` do banco
    - Deve concluir em até 30 dias após `deletion_requested_at`
    - Celery Beat agenda verificação diária de contas com `deletion_requested_at` há mais de 30 dias
    - _Requirements: 8.4_

  - [ ]* 14.3 Escrever testes unitários para controles de acesso
    - Testar que middleware bloqueia acesso a `Analysis` de outro usuário e registra evento
    - Testar que `delete_user_account` remove todos os dados associados (mock S3 e banco)
    - _Requirements: 8.4, 8.5, 8.6_

- [~] 15. Checkpoint — Backend completo
  - Garantir que todos os testes unitários passam e cobertura ≥ 85% nos módulos `analyzers/`. Perguntar ao usuário se há ajustes antes de prosseguir para testes de integração e frontend.


- [ ] 16. Testes de integração do pipeline
  - [~] 16.1 Implementar testes de integração do pipeline de vídeo
    - `tests/integration/test_video_pipeline.py` — upload de vídeo real (30–60s), aguarda conclusão via polling, verifica que `Report` contém as 4 dimensões com scores em [0, 100]
    - _Requirements: 2.3, 3.4, 4.5, 5.4, 6.1, 6.2_

  - [~] 16.2 Implementar testes de integração do pipeline em Modo_Audio
    - `tests/integration/test_audio_pipeline.py` — upload de áudio real, verifica que `posture_score=None` e `overall_score` é calculado com 3 dimensões
    - _Requirements: 2.7, 6.2, 6.9_

  - [~] 16.3 Implementar testes de falha parcial
    - `tests/integration/test_partial_failure.py` — simula falha de 1 worker; verifica que relatório é gerado com dimensão omitida e `omitted_dimensions` preenchido
    - _Requirements: 6.7, 6.8_

  - [~] 16.4 Implementar testes de exportação e histórico
    - `tests/integration/test_report_export.py` — verifica exportação PDF (bytes não-vazios) e JSON (schema correto)
    - `tests/integration/test_history_api.py` — verifica listagem, gráfico de evolução com 2+ análises, exclusão de análise
    - _Requirements: 6.6, 7.2, 7.3, 7.4, 7.7_

  - [ ]* 16.5 Escrever property test para timestamps (Property 3)
    - `tests/property/test_timestamps.py`
    - **Property 3: Timestamps sempre no formato HH:MM:SS e dentro da duração do arquivo**
    - Gerar com Hypothesis análises com duração aleatória e resultados com timestamps aleatórios; verificar formato `^\d{2}:\d{2}:\d{2}$` e que `t_seconds <= duration`
    - **Validates: Requirements 2.4, 3.3, 4.4**


- [ ] 17. Frontend SPA
  - [~] 17.1 Criar estrutura do projeto frontend
    - Inicializar projeto com Vite + React + TypeScript
    - Configurar roteamento (React Router): `/login`, `/register`, `/upload`, `/analyses/:id`, `/history`
    - Configurar cliente HTTP (axios) com interceptor para JWT e retry automático (até 3 tentativas com backoff exponencial)
    - _Requirements: 1.6, 1.13_

  - [~] 17.2 Implementar telas de autenticação
    - Componentes `LoginPage` e `RegisterPage` com formulários validados
    - Armazenar JWT em `httpOnly` cookie ou `localStorage` (conforme política de segurança)
    - Redirecionar para `/upload` após login bem-sucedido
    - _Requirements: 8.5_

  - [~] 17.3 Implementar tela de upload
    - Componente `UploadPage` com seletor de tipo de mídia (vídeo/áudio) e campo opcional de tema
    - Barra de progresso de upload via `XMLHttpRequest` com eventos `progress`
    - Exibir mensagens de erro descritivas para formato inválido, tamanho excedido, duração fora do intervalo
    - Após upload bem-sucedido, redirecionar para `/analyses/:id` e conectar WebSocket para acompanhar progresso
    - _Requirements: 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13_

  - [~] 17.4 Implementar tela de visualização do relatório
    - Componente `ReportPage` que exibe: pontuações por dimensão (gauge/barra), resumo executivo (pontos fortes e melhorias), feedback por dimensão, transcrição com erros destacados visualmente
    - Indicar claramente quando análise foi em Modo_Audio (postura omitida)
    - Botões de exportação PDF e JSON
    - _Requirements: 6.2, 6.3, 6.4, 6.6, 6.9, 4.7_

  - [~] 17.5 Implementar tela de histórico e gráfico de evolução
    - Componente `HistoryPage` com lista de análises em ordem cronológica decrescente
    - Gráfico de linha (Recharts ou Chart.js) com evolução temporal das pontuações por dimensão (visível com ≥ 2 análises)
    - Mensagem de estado vazio quando sem análises
    - Ação de exclusão de análise com confirmação
    - _Requirements: 7.2, 7.3, 7.4, 7.5, 7.7, 7.9_

  - [ ]* 17.6 Escrever testes unitários para componentes frontend
    - Testar `UploadPage`: exibição de erro para formato inválido, barra de progresso renderizada
    - Testar `ReportPage`: pontuação geral calculada corretamente, seção de postura ausente em Modo_Audio
    - Testar `HistoryPage`: mensagem de estado vazio, gráfico ausente com < 2 análises
    - _Requirements: 1.9, 6.9, 7.5, 7.9_

- [~] 18. Checkpoint final — Garantir que todos os testes passam
  - Executar suite completa: `pytest tests/ --cov=app --cov-report=term-missing`
  - Verificar cobertura ≥ 85% em `analyzers/` e ≥ 80% em `UploadValidator` e `ReportGenerator`
  - Verificar que todas as 7 Correctness Properties têm ao menos 1 teste PBT correspondente
  - Perguntar ao usuário se há ajustes finais antes de encerrar.


## Notes

- Tarefas marcadas com `*` são opcionais e podem ser puladas para um MVP mais rápido, mas são necessárias para atingir a cobertura mínima de 85%.
- Cada tarefa referencia os requisitos específicos que satisfaz para rastreabilidade completa.
- As 7 Correctness Properties do design são cobertas pelos testes PBT nas tarefas 4.3, 6.3, 7.3, 8.3, 9.3, 11.3 e 16.5.
- O pipeline assíncrono (Celery + Redis) deve estar rodando localmente via `docker-compose up` antes de executar testes de integração.
- Checkpoints nas tarefas 10, 15 e 18 garantem validação incremental antes de avançar para a próxima fase.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["2.1", "2.2"] },
    { "id": 1, "tasks": ["2.3", "3.1"] },
    { "id": 2, "tasks": ["3.2", "4.1"] },
    { "id": 3, "tasks": ["3.3", "4.2", "4.3", "5.1"] },
    { "id": 4, "tasks": ["4.4", "5.2", "5.3"] },
    { "id": 5, "tasks": ["6.1", "7.1", "8.1", "9.1"] },
    { "id": 6, "tasks": ["6.2", "6.3", "7.2", "7.3", "8.2", "8.3", "9.2", "9.3"] },
    { "id": 7, "tasks": ["11.1", "12.1"] },
    { "id": 8, "tasks": ["11.2", "11.3", "12.2", "13.1"] },
    { "id": 9, "tasks": ["12.3", "13.2", "14.1", "14.2"] },
    { "id": 10, "tasks": ["13.3", "14.3"] },
    { "id": 11, "tasks": ["16.1", "16.2", "16.3", "16.4"] },
    { "id": 12, "tasks": ["16.5", "17.1"] },
    { "id": 13, "tasks": ["17.2", "17.3"] },
    { "id": 14, "tasks": ["17.4", "17.5"] },
    { "id": 15, "tasks": ["17.6"] }
  ]
}
```
