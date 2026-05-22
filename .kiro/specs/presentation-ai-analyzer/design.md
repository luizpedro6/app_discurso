# Design Document — Presentation AI Analyzer

## Overview

O Presentation AI Analyzer é um sistema web que recebe uploads de vídeo ou áudio de apresentações e retorna um relatório estruturado com pontuações e feedback personalizado em até quatro dimensões: postura corporal (somente vídeo), discurso e oratória, erros de linguagem e conteúdo da apresentação. O sistema mantém histórico de análises por usuário com gráfico de evolução temporal.

### Principais decisões de design

- **Processamento assíncrono**: análise de mídia é computacionalmente intensiva e pode levar vários minutos; o pipeline é executado em background via fila de tarefas, liberando a API para responder imediatamente ao cliente.
- **Arquitetura modular de analisadores**: cada dimensão de análise é um módulo independente, permitindo execução paralela e substituição/atualização individual de modelos de IA.
- **Transcrição centralizada**: a transcrição do áudio é gerada uma única vez e compartilhada entre os analisadores de linguagem e conteúdo, evitando reprocessamento.
- **Separação entre armazenamento de mídia e metadados**: arquivos de mídia ficam em object storage (S3-compatible), enquanto metadados e relatórios ficam em banco relacional.

---

## Architecture

O sistema segue uma arquitetura de três camadas com pipeline de processamento assíncrono:

```mermaid
graph TD
    subgraph Cliente
        UI[Frontend SPA]
    end

    subgraph API Layer
        GW[API Gateway / FastAPI]
        WS[WebSocket Server\nStatus em tempo real]
    end

    subgraph Queue & Workers
        BRK[Message Broker\nRedis]
        ORC[Orchestrator Worker\nCelery]
        WP[Posture Worker\nMediaPipe]
        WD[Speech Worker\nlibrosa + pyannote]
        WL[Language Worker\nOpenAI Whisper + LLM]
        WC[Content Worker\nLLM]
        WR[Report Worker]
    end

    subgraph Storage
        S3[Object Storage\nS3-compatible]
        DB[(PostgreSQL)]
        CACHE[Redis Cache]
    end

    UI -->|upload + REST| GW
    UI <-->|status updates| WS
    GW -->|enqueue job| BRK
    GW -->|salva metadados| DB
    GW -->|upload arquivo| S3
    BRK --> ORC
    ORC -->|subtarefas paralelas| WP
    ORC -->|subtarefas paralelas| WD
    ORC -->|subtarefas paralelas| WL
    ORC -->|subtarefas paralelas| WC
    WP & WD & WL & WC --> WR
    WR -->|salva relatório| DB
    WR -->|notifica| WS
    WP & WD & WL & WC -->|lê mídia| S3
```

### Fluxo de processamento

1. Cliente faz upload do arquivo via `POST /analyses` (multipart).
2. API valida formato, tamanho e duração; persiste metadados no banco; envia arquivo ao object storage; enfileira job no Redis.
3. Orchestrator Worker recebe o job, determina o tipo de mídia e dispara subtarefas em paralelo (postura apenas para vídeo).
4. Cada worker analisa sua dimensão e persiste resultados parciais no banco.
5. Report Worker aguarda conclusão de todos os workers, consolida o relatório e notifica o cliente via WebSocket.
6. Cliente exibe o relatório completo.

---

## Components and Interfaces

### 1. API Layer (FastAPI)

Responsável por receber requisições HTTP, validar entradas, gerenciar autenticação e enfileirar jobs.

```
POST   /analyses                  — inicia nova análise (upload)
GET    /analyses/{id}             — retorna status ou relatório completo
GET    /analyses                  — lista histórico do usuário
DELETE /analyses/{id}             — solicita exclusão de análise
GET    /analyses/{id}/report/pdf  — exporta relatório em PDF
GET    /analyses/{id}/report/json — exporta relatório em JSON
WS     /analyses/{id}/status      — stream de progresso em tempo real

POST   /auth/register
POST   /auth/login
POST   /auth/logout
DELETE /auth/account              — exclusão de conta e dados
```

### 2. Upload Validator

Módulo executado na API antes de enfileirar o job.

```python
class UploadValidator:
    ALLOWED_VIDEO_FORMATS: set[str]   # mp4, mov, avi, webm
    ALLOWED_AUDIO_FORMATS: set[str]   # mp3, wav, m4a, aac
    MAX_VIDEO_SIZE_BYTES: int         # 2 GB
    MAX_AUDIO_SIZE_BYTES: int         # 500 MB
    MIN_DURATION_SECONDS: int         # 30
    MAX_DURATION_SECONDS: int         # 3600

    def validate(self, file: UploadFile, media_type: MediaType) -> ValidationResult
    def probe_duration(self, file_path: str) -> float  # usa ffprobe
```

### 3. Orchestrator Worker

Celery task que coordena o pipeline de análise.

```python
@celery.task
def orchestrate_analysis(analysis_id: str, media_type: MediaType) -> None:
    """
    Dispara subtarefas em paralelo e aguarda conclusão.
    Para vídeo: postura + discurso + linguagem + conteúdo
    Para áudio: discurso + linguagem + conteúdo
    """
```

### 4. Posture Analyzer (MediaPipe)

Processa frames do vídeo a cada 5 segundos usando MediaPipe Pose para detectar 33 landmarks corporais.

```python
class PostureAnalyzer:
    def analyze(self, video_path: str) -> PostureResult
    def _extract_frames(self, video_path: str, interval_sec: int = 5) -> list[Frame]
    def _detect_landmarks(self, frame: Frame) -> PoseLandmarks | None
    def _evaluate_alignment(self, landmarks: PoseLandmarks) -> AlignmentScore
    def _evaluate_shoulders(self, landmarks: PoseLandmarks) -> ShoulderScore
    def _evaluate_hands(self, landmarks: PoseLandmarks) -> HandScore
    def _evaluate_eye_contact(self, landmarks: PoseLandmarks) -> EyeContactScore
    def _compute_score(self, scores: list[DimensionScore], visible_ratio: float) -> int
    def _generate_feedback(self, issues: list[PostureIssue]) -> list[Recommendation]
```

### 5. Speech Analyzer (librosa + pyannote)

Analisa características acústicas do áudio: ritmo, entonação, pausas e volume.

```python
class SpeechAnalyzer:
    def analyze(self, audio_path: str) -> SpeechResult
    def _extract_audio(self, media_path: str) -> str  # ffmpeg para vídeo
    def _compute_speech_rate(self, audio: np.ndarray, sr: int) -> SpeechRate
    def _analyze_intonation(self, audio: np.ndarray, sr: int) -> IntonationScore
    def _detect_long_pauses(self, audio: np.ndarray, sr: int, threshold_sec: float = 3.0) -> list[Pause]
    def _analyze_volume(self, audio: np.ndarray) -> VolumeScore
    def _check_audio_quality(self, audio: np.ndarray, sr: int) -> float  # SNR em dB
    def _compute_score(self, rhythm: int, intonation: int, pauses: int, volume: int) -> int
```

### 6. Language Analyzer (Whisper + LLM)

Gera transcrição via OpenAI Whisper e analisa erros gramaticais e vícios de linguagem via LLM.

```python
class LanguageAnalyzer:
    def analyze(self, audio_path: str) -> LanguageResult
    def transcribe(self, audio_path: str) -> Transcription  # Whisper large-v3
    def _detect_grammar_errors(self, transcription: Transcription) -> list[GrammarError]
    def _detect_filler_words(self, transcription: Transcription) -> list[FillerWordOccurrence]
    def _compute_score(self, errors: list[GrammarError], fillers: list[FillerWordOccurrence]) -> int
    def _generate_feedback(self, errors, fillers) -> list[Recommendation]
```

### 7. Content Analyzer (LLM)

Avalia estrutura narrativa, coerência temática e clareza das ideias usando LLM (GPT-4o ou equivalente).

```python
class ContentAnalyzer:
    def analyze(self, transcription: Transcription, topic: str | None = None) -> ContentResult
    def _identify_structure(self, text: str) -> NarrativeStructure
    def _evaluate_coherence(self, text: str, topic: str | None) -> CoherenceScore
    def _evaluate_clarity(self, text: str) -> ClarityScore
    def _compute_score(self, structure, coherence, clarity) -> int
    def _generate_feedback(self, analysis: ContentAnalysis) -> list[Recommendation]
```

### 8. Report Generator

Consolida resultados de todos os analisadores em um relatório estruturado.

```python
class ReportGenerator:
    def generate(self, analysis_id: str, results: dict[str, AnalyzerResult]) -> Report
    def _compute_overall_score(self, results: dict[str, AnalyzerResult]) -> int
    def _build_executive_summary(self, results: dict[str, AnalyzerResult]) -> ExecutiveSummary
    def export_pdf(self, report: Report) -> bytes
    def export_json(self, report: Report) -> dict
```

---

## Data Models

### Analysis

```python
class Analysis(Base):
    id: UUID
    user_id: UUID
    media_type: Enum["video", "audio"]
    original_filename: str
    storage_key: str          # chave no object storage
    topic: str | None         # tema informado pelo usuário
    duration_seconds: float
    status: Enum["pending", "processing", "completed", "failed"]
    created_at: datetime
    completed_at: datetime | None
    error_message: str | None
```

### Report

```python
class Report(Base):
    id: UUID
    analysis_id: UUID         # FK → Analysis
    overall_score: int        # 0–100, média ponderada das dimensões disponíveis
    posture_score: int | None
    speech_score: int | None
    language_score: int | None
    content_score: int | None
    executive_summary: JSON   # {strengths: [...], improvements: [...]}
    posture_result: JSON | None
    speech_result: JSON | None
    language_result: JSON | None
    content_result: JSON | None
    transcription: str | None
    omitted_dimensions: list[str]
    created_at: datetime
    expires_at: datetime      # created_at + 12 meses
```

### PostureResult (JSON schema)

```json
{
  "score": 78,
  "visible_ratio": 0.92,
  "is_partial": false,
  "issues": [
    {
      "timestamp": "00:02:15",
      "aspect": "shoulder_alignment",
      "description": "Ombros inclinados para a esquerda",
      "severity": "medium"
    }
  ],
  "recommendations": [
    {
      "aspect": "shoulder_alignment",
      "timestamp": "00:02:15",
      "text": "Mantenha os ombros nivelados..."
    }
  ]
}
```

### SpeechResult (JSON schema)

```json
{
  "score": 82,
  "speech_rate_wpm": 145,
  "speech_rate_classification": "adequate",
  "long_pauses": [{"timestamp": "00:05:30", "duration_sec": 4.2}],
  "subdimension_scores": {
    "rhythm": 22,
    "intonation": 20,
    "pauses": 21,
    "volume": 19
  },
  "recommendations": [...]
}
```

### LanguageResult (JSON schema)

```json
{
  "score": 71,
  "transcription_word_count": 1240,
  "grammar_errors": [
    {"text": "...", "error_type": "concordancia_verbal", "suggestion": "..."}
  ],
  "filler_words": [
    {"word": "né", "count": 18, "timestamps": ["00:01:05", "..."]}
  ],
  "recommendations": [...]
}
```

### ContentResult (JSON schema)

```json
{
  "score": 85,
  "has_introduction": true,
  "has_development": true,
  "has_conclusion": false,
  "thematic_segments": 4,
  "coherence_score": 88,
  "clarity_score": 79,
  "weak_transitions": [{"timestamp": "00:08:10", "description": "..."}],
  "recommendations": [...]
}
```

### User

```python
class User(Base):
    id: UUID
    email: str
    hashed_password: str
    created_at: datetime
    deletion_requested_at: datetime | None
```

### Diagrama ER simplificado

```mermaid
erDiagram
    USER ||--o{ ANALYSIS : "possui"
    ANALYSIS ||--o| REPORT : "gera"

    USER {
        uuid id PK
        string email
        string hashed_password
        datetime created_at
    }
    ANALYSIS {
        uuid id PK
        uuid user_id FK
        string media_type
        string status
        string storage_key
        float duration_seconds
        datetime created_at
    }
    REPORT {
        uuid id PK
        uuid analysis_id FK
        int overall_score
        int posture_score
        int speech_score
        int language_score
        int content_score
        json executive_summary
        datetime created_at
        datetime expires_at
    }
```

---

## Correctness Properties

*Uma propriedade é uma característica ou comportamento que deve ser verdadeiro em todas as execuções válidas do sistema — essencialmente, uma declaração formal sobre o que o sistema deve fazer. As propriedades servem como ponte entre especificações legíveis por humanos e garantias de corretude verificáveis por máquina.*

### Property 1: Score de dimensão sempre no intervalo [0, 100]

*Para qualquer* conjunto de entradas válidas fornecidas a qualquer analisador (PostureAnalyzer, SpeechAnalyzer, LanguageAnalyzer, ContentAnalyzer), a pontuação calculada pelo método `_compute_score` deve ser um inteiro no intervalo fechado [0, 100].

**Validates: Requirements 2.3, 3.4, 4.5, 5.4**

### Property 2: Pontuação geral é a média ponderada das dimensões disponíveis

*Para qualquer* subconjunto não-vazio de dimensões disponíveis (postura, discurso, linguagem, conteúdo), a pontuação geral (`overall_score`) calculada pelo `ReportGenerator` deve ser exatamente igual à média aritmética das pontuações das dimensões presentes, arredondada para o inteiro mais próximo. Dimensões com score `None` (omitidas) não devem influenciar o cálculo.

**Validates: Requirements 6.2, 6.8**

### Property 3: Timestamps sempre no formato HH:MM:SS e dentro da duração do arquivo

*Para qualquer* arquivo de mídia com duração `D` segundos e para qualquer timestamp `t` registrado em qualquer resultado de analisador (PostureResult, SpeechResult, LanguageResult), `t` deve estar no formato `HH:MM:SS` e o valor em segundos correspondente deve satisfazer `0 <= t_seconds <= D`.

**Validates: Requirements 2.4, 3.3, 4.4**

### Property 4: Feedback sempre contém entre 3 e 5 recomendações por dimensão

*Para qualquer* conjunto de problemas identificados por qualquer analisador, o método `_generate_feedback` deve retornar uma lista com no mínimo 3 e no máximo 5 recomendações. Esta invariante deve valer independentemente do número de issues detectados na entrada.

**Validates: Requirements 2.5, 3.5, 4.6, 5.5**

### Property 5: Em Modo_Audio, postura nunca aparece no relatório

*Para qualquer* análise cujo `media_type` seja `"audio"`, o relatório gerado deve ter `posture_score` igual a `None` e a dimensão de postura corporal não deve aparecer na lista de dimensões analisadas nem no cálculo da pontuação geral.

**Validates: Requirements 2.7, 6.2, 6.9**

### Property 6: Relatório sempre contém pelo menos 1 dimensão analisada

*Para qualquer* análise concluída com sucesso, o relatório gerado deve conter ao menos uma dimensão com score não-nulo. Um relatório com todas as dimensões omitidas não deve ser gerado — nesse caso o status da análise deve ser `"failed"`.

**Validates: Requirements 6.1, 6.8**

### Property 7: Validação rejeita entradas inválidas de forma consistente

*Para qualquer* arquivo cujo formato não pertença ao conjunto de formatos suportados, ou cujo tamanho exceda o limite correspondente ao tipo de mídia, o `UploadValidator.validate()` deve retornar um `ValidationResult` com `is_valid=False` e uma mensagem de erro descritiva. Nenhum arquivo inválido deve ser enfileirado para processamento.

**Validates: Requirements 1.9, 1.10, 1.11, 1.12**

---

## Error Handling

### 1. Falhas de Upload

| Cenário | Comportamento |
|---|---|
| Formato não suportado | `UploadValidator` rejeita antes do upload; retorna HTTP 422 com lista de formatos aceitos |
| Tamanho excede limite | `UploadValidator` rejeita; retorna HTTP 413 com o limite correspondente (2 GB vídeo / 500 MB áudio) |
| Duração fora do intervalo | `UploadValidator` rejeita após `ffprobe`; retorna HTTP 422 com duração mínima/máxima |
| Falha de conexão durante upload | API detecta stream interrompido; descarta arquivo parcial do object storage; retorna HTTP 499 com opção de retry; cliente tenta automaticamente até 3 vezes com backoff exponencial |

### 2. Falha em Worker Individual

Cada worker Celery é executado de forma independente. Se um analisador falhar:

- O worker registra o erro no campo `error_message` do resultado parcial no banco.
- O Orchestrator Worker **não cancela** os demais workers em execução.
- O Report Worker detecta a dimensão ausente, marca-a em `omitted_dimensions` e gera o relatório com as dimensões disponíveis.
- O relatório indica claramente qual dimensão foi omitida e o motivo (ex.: `"speech_analysis_failed": "audio quality below threshold"`).
- Se **todos** os workers falharem, o Report Worker não gera relatório e transiciona o status da análise para `"failed"`.

```python
# Exemplo de tratamento no Orchestrator
try:
    result = analyzer_task.apply_async(...)
    result.get(timeout=600)
except (SoftTimeLimitExceeded, Exception) as e:
    partial_results[dimension] = AnalyzerError(reason=str(e))
    # continua para os demais workers
```

### 3. Falha Total do Pipeline

Se o Report Worker não conseguir gerar o relatório (ex.: banco indisponível, erro interno):

- O status da análise é marcado como `"failed"` no banco.
- O sistema envia notificação por e-mail ao usuário em até 5 minutos (Requirement 6.7).
- O e-mail contém um link para reprocessar a análise sem custo adicional.
- O arquivo de mídia é mantido no object storage por 48 horas para permitir o reprocessamento.

### 4. Qualidade de Áudio Insuficiente

Quando o `SpeechAnalyzer._check_audio_quality()` detecta SNR abaixo de 10 dB:

- O worker registra `speech_quality_insufficient: true` no resultado.
- A pontuação de discurso é omitida (`speech_score: null`).
- O relatório exibe aviso: *"A análise de discurso foi prejudicada pela qualidade do áudio (SNR < 10 dB). Recomenda-se reenviar o arquivo com melhor qualidade de gravação."*
- As demais dimensões (linguagem, conteúdo, postura) continuam sendo analisadas normalmente.

### 5. Idioma Não Suportado

Quando o `LanguageAnalyzer` detecta um idioma não suportado na transcrição:

- O worker registra o idioma detectado (ex.: `detected_language: "ja"`) e encerra sem gerar score.
- O relatório exibe: *"Análise de linguagem não disponível para o idioma detectado: japonês. Idiomas suportados: português, inglês, espanhol."*
- A transcrição bruta ainda é exibida no relatório para referência do usuário.
- As demais dimensões não dependentes de idioma (postura, discurso acústico) continuam disponíveis.

### 6. Timeout de Processamento

O pipeline tem um limite máximo de 10 minutos (600 segundos) por análise (Requirement 6.5):

- Cada worker Celery tem `soft_time_limit=540` e `time_limit=600` segundos.
- Ao atingir `soft_time_limit`, o worker salva o estado parcial e lança `SoftTimeLimitExceeded`.
- O Orchestrator trata a exceção, marca a dimensão como `"timed_out"` e prossegue.
- Se o pipeline completo ultrapassar 10 minutos, o status é marcado como `"failed"` e o usuário é notificado por e-mail com opção de reprocessamento.
- Um job de monitoramento (`celery beat`) verifica análises com status `"processing"` há mais de 12 minutos e as marca como `"failed"` automaticamente (proteção contra workers zumbis).

---

## Testing Strategy

### Abordagem Geral

A estratégia adota uma abordagem dual: **testes unitários** para comportamentos específicos e casos de borda, e **testes baseados em propriedades (PBT)** para verificar as invariantes universais definidas nas Correctness Properties. As duas abordagens são complementares.

### 1. Testes Unitários por Analisador

Cada módulo de análise é testado de forma isolada com mocks das dependências externas (MediaPipe, Whisper, LLM, ffmpeg).

```
tests/
├── unit/
│   ├── test_upload_validator.py      # formatos, tamanhos, durações
│   ├── test_posture_analyzer.py      # landmarks, scores, feedback
│   ├── test_speech_analyzer.py       # ritmo, pausas, SNR, scores
│   ├── test_language_analyzer.py     # transcrição, erros, vícios
│   ├── test_content_analyzer.py      # estrutura, coerência, clareza
│   └── test_report_generator.py      # consolidação, média ponderada, exports
```

Foco dos testes unitários:
- Casos de borda: arquivo sem áudio, apresentador invisível em >50% dos frames, transcrição com <50 palavras.
- Comportamentos específicos: classificação de velocidade de fala (lenta/adequada/rápida), detecção de pausas >3s.
- Cenários de erro: SNR insuficiente, idioma não suportado, timeout.

### 2. Testes de Integração do Pipeline Completo

Verificam o fluxo end-to-end desde o upload até a geração do relatório, usando arquivos de mídia reais de curta duração (30–60 segundos).

```
tests/
├── integration/
│   ├── test_video_pipeline.py        # pipeline completo para vídeo
│   ├── test_audio_pipeline.py        # pipeline em Modo_Audio
│   ├── test_partial_failure.py       # 1 worker falha, relatório parcial
│   ├── test_report_export.py         # exportação PDF e JSON
│   └── test_history_api.py           # histórico, gráfico de evolução
```

### 3. Property-Based Tests (PBT)

Utilizar **pytest** com **Hypothesis** para implementar os testes das Correctness Properties. Cada propriedade deve ser executada com no mínimo 100 iterações.

```
tests/
└── property/
    ├── test_score_bounds.py          # Property 1: scores em [0, 100]
    ├── test_overall_score.py         # Property 2: média ponderada
    ├── test_timestamps.py            # Property 3: formato e limites
    ├── test_feedback_count.py        # Property 4: entre 3 e 5 recomendações
    ├── test_audio_mode.py            # Property 5: postura ausente em Modo_Audio
    ├── test_report_dimensions.py     # Property 6: ao menos 1 dimensão
    └── test_upload_validation.py     # Property 7: rejeição de entradas inválidas
```

Exemplo de estrutura de um teste PBT:

```python
# Feature: presentation-ai-analyzer, Property 1: Score de dimensão sempre em [0, 100]
from hypothesis import given, settings
from hypothesis import strategies as st
from analyzers.posture import PostureAnalyzer

@given(
    scores=st.lists(
        st.floats(min_value=0.0, max_value=1.0),
        min_size=1, max_size=100
    ),
    visible_ratio=st.floats(min_value=0.0, max_value=1.0)
)
@settings(max_examples=100)
def test_posture_score_always_in_bounds(scores, visible_ratio):
    """Feature: presentation-ai-analyzer, Property 1: Score de dimensão sempre em [0, 100]"""
    analyzer = PostureAnalyzer()
    result = analyzer._compute_score(scores, visible_ratio)
    assert 0 <= result <= 100
    assert isinstance(result, int)
```

Configuração recomendada (`pyproject.toml`):

```toml
[tool.pytest.ini_options]
addopts = "--tb=short"

[tool.hypothesis]
max_examples = 100
deriving = "best-effort"
```

### 4. Testes de Carga

Verificam o comportamento do sistema sob múltiplos uploads e processamentos simultâneos.

| Cenário | Ferramenta | Critério de Aceitação |
|---|---|---|
| 10 uploads simultâneos de vídeo (100 MB cada) | Locust | Nenhum upload falha; tempo médio < 30s |
| 20 análises em paralelo na fila | Celery + pytest | Todas concluídas em < 10 min; sem deadlock |
| Upload de arquivo no limite (2 GB) | pytest + arquivo sintético | Upload completo sem timeout; validação correta |
| Pico de 50 requisições/s na API | Locust | P95 latência < 500ms; 0% de erros 5xx |

### 5. Ferramentas e Dependências de Teste

```toml
[tool.poetry.group.test.dependencies]
pytest = "^8.3.0"
pytest-asyncio = "^0.24.0"
pytest-cov = "^5.0.0"
hypothesis = "^6.112.0"      # PBT
factory-boy = "^3.3.0"       # fixtures de dados
respx = "^0.21.0"            # mock de HTTP (LLM APIs)
locust = "^2.31.0"           # testes de carga
```

### 6. Cobertura Mínima

- Cobertura de linhas: **≥ 85%** para módulos de análise (`analyzers/`).
- Cobertura de branches: **≥ 80%** para `UploadValidator` e `ReportGenerator`.
- Todas as 7 Correctness Properties devem ter ao menos 1 teste PBT correspondente.
- Cada cenário de erro documentado na seção Error Handling deve ter ao menos 1 teste unitário ou de integração.
