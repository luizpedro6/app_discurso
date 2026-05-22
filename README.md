# Presentation AI Analyzer

App com IA que analisa apresentações e discursos a partir de vídeo ou áudio.

## O que o app faz

- Analisa **postura corporal** (somente vídeo)
- Avalia **discurso e oratória** (ritmo, entonação, pausas, volume)
- Identifica **erros de linguagem** e vícios de linguagem
- Avalia o **conteúdo** da apresentação (estrutura, coerência, clareza)
- Gera um **relatório completo** com pontuações e recomendações personalizadas

## Pré-requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- [Node.js 18+](https://nodejs.org/)
- Chave de API da OpenAI ([obter aqui](https://platform.openai.com/api-keys))

## Como rodar

### 1. Configure o ambiente

```bash
cp .env.example .env
```

Edite o `.env` e preencha sua chave OpenAI:
```
OPENAI_API_KEY=sk-sua-chave-aqui
```

### 2. Suba os serviços (backend)

```bash
docker compose up --build -d
```

### 3. Rode as migrações do banco

```bash
docker compose exec api alembic upgrade head
```

### 4. Crie o bucket de armazenamento

```bash
docker compose exec api python -c "import boto3; b=boto3.client('s3',endpoint_url='http://minio:9000',aws_access_key_id='minioadmin',aws_secret_access_key='minioadmin'); b.create_bucket(Bucket='media'); print('Bucket criado!')"
```

### 5. Rode o frontend

```bash
cd frontend
npm install
npm run dev
```

Acesse: **http://localhost:5173**

## Para parar

```bash
docker compose down
```

Os dados ficam salvos. Para retomar: `docker compose up -d`

## URLs

| Serviço | URL |
|---|---|
| Frontend | http://localhost:5173 |
| API | http://localhost:8000 |
| Docs da API | http://localhost:8000/docs |
| MinIO console | http://localhost:9001 |

## Tecnologias

- **Backend**: Python, FastAPI, Celery, PostgreSQL, Redis
- **IA**: MediaPipe (postura), librosa (discurso), faster-whisper (transcrição), OpenAI GPT (linguagem e conteúdo)
- **Frontend**: React, TypeScript, Vite
- **Infraestrutura**: Docker, MinIO (object storage)
