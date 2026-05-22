import { useState, useRef, ChangeEvent, FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'

type MediaType = 'video' | 'audio'

type UploadState =
  | { phase: 'idle' }
  | { phase: 'uploading'; progress: number }
  | { phase: 'processing'; statusMessage: string }
  | { phase: 'error'; message: string }

const ACCEPT_MAP: Record<MediaType, string> = {
  video: '.mp4,.mov,.avi,.webm',
  audio: '.mp3,.wav,.m4a,.aac',
}

const WS_BASE = 'ws://localhost:8000/ws/analyses'

const UploadPage = () => {
  const navigate = useNavigate()
  const { token, logout } = useAuth()

  const [mediaType, setMediaType] = useState<MediaType>('video')
  const [file, setFile] = useState<File | null>(null)
  const [topic, setTopic] = useState('')
  const [state, setState] = useState<UploadState>({ phase: 'idle' })

  const fileInputRef = useRef<HTMLInputElement>(null)
  const wsRef = useRef<WebSocket | null>(null)

  // When media type changes, clear the selected file so the accept filter resets
  const handleMediaTypeChange = (type: MediaType) => {
    setMediaType(type)
    setFile(null)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null
    setFile(selected)
    if (state.phase === 'error') {
      setState({ phase: 'idle' })
    }
  }

  const connectWebSocket = (analysisId: string) => {
    const url = `${WS_BASE}/${analysisId}/status?token=${token}`
    const ws = new WebSocket(url)
    wsRef.current = ws

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data as string) as {
          status?: string
          message?: string
          step?: string
        }

        if (data.status === 'completed') {
          ws.close()
          navigate(`/analyses/${analysisId}`)
          return
        }

        if (data.status === 'failed') {
          ws.close()
          setState({
            phase: 'error',
            message: data.message ?? 'O processamento falhou. Tente novamente.',
          })
          return
        }

        // Intermediate progress messages
        const stepLabel = data.step ?? data.message ?? 'Processando…'
        setState({ phase: 'processing', statusMessage: stepLabel })
      } catch {
        // ignore malformed messages
      }
    }

    ws.onerror = () => {
      setState({
        phase: 'error',
        message: 'Erro na conexão com o servidor. Verifique sua conexão e tente novamente.',
      })
    }

    ws.onclose = (event) => {
      // Only treat unexpected closes as errors (code 1000 = normal close)
      if (event.code !== 1000 && state.phase === 'processing') {
        setState({
          phase: 'error',
          message: 'Conexão encerrada inesperadamente. Recarregue a página para verificar o status.',
        })
      }
    }
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()

    if (!file) {
      setState({ phase: 'error', message: 'Selecione um arquivo antes de continuar.' })
      return
    }

    const formData = new FormData()
    formData.append('file', file)
    formData.append('media_type', mediaType)
    if (topic.trim()) {
      formData.append('topic', topic.trim())
    }

    const xhr = new XMLHttpRequest()

    xhr.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable) {
        const pct = Math.round((event.loaded / event.total) * 100)
        setState({ phase: 'uploading', progress: pct })
      }
    })

    xhr.addEventListener('load', () => {
      if (xhr.status === 202) {
        try {
          const body = JSON.parse(xhr.responseText) as { analysis_id?: string; id?: string }
          const analysisId = body.analysis_id ?? body.id ?? ''
          if (!analysisId) {
            setState({ phase: 'error', message: 'Resposta inesperada do servidor. Tente novamente.' })
            return
          }
          setState({ phase: 'processing', statusMessage: 'Iniciando análise…' })
          connectWebSocket(analysisId)
        } catch {
          setState({ phase: 'error', message: 'Resposta inesperada do servidor. Tente novamente.' })
        }
        return
      }

      if (xhr.status === 413) {
        const limit = mediaType === 'video' ? '2 GB' : '500 MB'
        setState({
          phase: 'error',
          message: `O arquivo excede o tamanho máximo permitido para ${mediaType === 'video' ? 'vídeo' : 'áudio'} (${limit}). Envie um arquivo menor.`,
        })
        return
      }

      if (xhr.status === 422) {
        let detail = ''
        try {
          const body = JSON.parse(xhr.responseText) as { detail?: string | { msg?: string }[] }
          if (typeof body.detail === 'string') {
            detail = body.detail
          } else if (Array.isArray(body.detail)) {
            detail = body.detail.map((d) => d.msg ?? '').join(' ')
          }
        } catch {
          // ignore
        }
        const formats =
          mediaType === 'video'
            ? 'MP4, MOV, AVI ou WebM'
            : 'MP3, WAV, M4A ou AAC'
        setState({
          phase: 'error',
          message:
            detail ||
            `Arquivo inválido. Formatos aceitos para ${mediaType === 'video' ? 'vídeo' : 'áudio'}: ${formats}.`,
        })
        return
      }

      setState({
        phase: 'error',
        message: `Erro ao enviar o arquivo (código ${xhr.status}). Tente novamente.`,
      })
    })

    xhr.addEventListener('error', () => {
      setState({
        phase: 'error',
        message: 'Falha de conexão durante o upload. Verifique sua internet e tente novamente.',
      })
    })

    xhr.addEventListener('abort', () => {
      setState({
        phase: 'error',
        message: 'Upload cancelado.',
      })
    })

    xhr.open('POST', '/api/analyses')
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    }
    xhr.send(formData)

    setState({ phase: 'uploading', progress: 0 })
  }

  const handleLogout = () => {
    if (wsRef.current) {
      wsRef.current.close()
    }
    logout()
  }

  const isSubmitting =
    state.phase === 'uploading' || state.phase === 'processing'

  return (
    <div
      style={{
        minHeight: '100vh',
        backgroundColor: '#f5f5f5',
        fontFamily: 'sans-serif',
      }}
    >
      {/* Top bar */}
      <header
        style={{
          backgroundColor: '#1976d2',
          color: '#fff',
          padding: '0.75rem 1.5rem',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Link
          to="/history"
          style={{
            color: '#fff',
            textDecoration: 'none',
            fontWeight: 600,
            fontSize: '0.95rem',
          }}
        >
          Histórico de análises
        </Link>
        <button
          onClick={handleLogout}
          style={{
            background: 'transparent',
            border: '1px solid rgba(255,255,255,0.7)',
            color: '#fff',
            padding: '0.35rem 0.9rem',
            borderRadius: '4px',
            cursor: 'pointer',
            fontSize: '0.9rem',
          }}
        >
          Sair
        </button>
      </header>

      {/* Main content */}
      <main
        style={{
          display: 'flex',
          justifyContent: 'center',
          padding: '2rem 1rem',
        }}
      >
        <div
          style={{
            backgroundColor: '#fff',
            padding: '2rem',
            borderRadius: '8px',
            boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
            width: '100%',
            maxWidth: '520px',
          }}
        >
          <h1
            style={{
              fontSize: '1.5rem',
              marginBottom: '1.5rem',
              textAlign: 'center',
            }}
          >
            Nova análise
          </h1>

          {/* Error message */}
          {state.phase === 'error' && (
            <div
              role="alert"
              style={{
                backgroundColor: '#fdecea',
                color: '#b71c1c',
                padding: '0.75rem 1rem',
                borderRadius: '4px',
                marginBottom: '1.25rem',
                fontSize: '0.9rem',
              }}
            >
              {state.message}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            {/* Media type selector */}
            <fieldset
              style={{
                border: '1px solid #ddd',
                borderRadius: '4px',
                padding: '0.75rem 1rem',
                marginBottom: '1.25rem',
              }}
            >
              <legend
                style={{
                  fontWeight: 600,
                  fontSize: '0.9rem',
                  padding: '0 0.25rem',
                }}
              >
                Tipo de mídia
              </legend>
              <label
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                  marginRight: '1.5rem',
                  cursor: 'pointer',
                  fontSize: '0.95rem',
                }}
              >
                <input
                  type="radio"
                  name="mediaType"
                  value="video"
                  checked={mediaType === 'video'}
                  onChange={() => handleMediaTypeChange('video')}
                  disabled={isSubmitting}
                />
                Vídeo
              </label>
              <label
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                  cursor: 'pointer',
                  fontSize: '0.95rem',
                }}
              >
                <input
                  type="radio"
                  name="mediaType"
                  value="audio"
                  checked={mediaType === 'audio'}
                  onChange={() => handleMediaTypeChange('audio')}
                  disabled={isSubmitting}
                />
                Áudio
              </label>
            </fieldset>

            {/* File input */}
            <div style={{ marginBottom: '1.25rem' }}>
              <label
                htmlFor="fileInput"
                style={{
                  display: 'block',
                  marginBottom: '0.4rem',
                  fontWeight: 600,
                  fontSize: '0.9rem',
                }}
              >
                Arquivo{' '}
                <span style={{ color: '#666', fontWeight: 400 }}>
                  ({mediaType === 'video' ? 'MP4, MOV, AVI, WebM' : 'MP3, WAV, M4A, AAC'})
                </span>
              </label>
              <input
                id="fileInput"
                ref={fileInputRef}
                type="file"
                accept={ACCEPT_MAP[mediaType]}
                onChange={handleFileChange}
                disabled={isSubmitting}
                style={{
                  display: 'block',
                  width: '100%',
                  padding: '0.5rem 0',
                  fontSize: '0.9rem',
                  cursor: isSubmitting ? 'not-allowed' : 'pointer',
                }}
              />
              {file && (
                <p
                  style={{
                    marginTop: '0.35rem',
                    fontSize: '0.8rem',
                    color: '#555',
                  }}
                >
                  {file.name} ({(file.size / 1024 / 1024).toFixed(1)} MB)
                </p>
              )}
            </div>

            {/* Topic field */}
            <div style={{ marginBottom: '1.5rem' }}>
              <label
                htmlFor="topic"
                style={{
                  display: 'block',
                  marginBottom: '0.4rem',
                  fontWeight: 600,
                  fontSize: '0.9rem',
                }}
              >
                Tema da apresentação{' '}
                <span style={{ color: '#888', fontWeight: 400 }}>(opcional)</span>
              </label>
              <input
                id="topic"
                type="text"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Ex.: Introdução ao Machine Learning"
                disabled={isSubmitting}
                style={{
                  width: '100%',
                  padding: '0.6rem 0.75rem',
                  border: '1px solid #ccc',
                  borderRadius: '4px',
                  fontSize: '0.95rem',
                  boxSizing: 'border-box',
                }}
              />
            </div>

            {/* Upload progress bar */}
            {state.phase === 'uploading' && (
              <div style={{ marginBottom: '1.25rem' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    marginBottom: '0.3rem',
                    fontSize: '0.85rem',
                    color: '#555',
                  }}
                >
                  <span>Enviando arquivo…</span>
                  <span>{state.progress}%</span>
                </div>
                <div
                  style={{
                    height: '8px',
                    backgroundColor: '#e0e0e0',
                    borderRadius: '4px',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    role="progressbar"
                    aria-valuenow={state.progress}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    style={{
                      height: '100%',
                      width: `${state.progress}%`,
                      backgroundColor: '#1976d2',
                      borderRadius: '4px',
                      transition: 'width 0.2s ease',
                    }}
                  />
                </div>
              </div>
            )}

            {/* Processing status */}
            {state.phase === 'processing' && (
              <div
                role="status"
                aria-live="polite"
                style={{
                  backgroundColor: '#e3f2fd',
                  color: '#0d47a1',
                  padding: '0.75rem 1rem',
                  borderRadius: '4px',
                  marginBottom: '1.25rem',
                  fontSize: '0.9rem',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                }}
              >
                <span
                  style={{
                    display: 'inline-block',
                    width: '14px',
                    height: '14px',
                    border: '2px solid #1976d2',
                    borderTopColor: 'transparent',
                    borderRadius: '50%',
                    animation: 'spin 0.8s linear infinite',
                    flexShrink: 0,
                  }}
                />
                {state.statusMessage}
              </div>
            )}

            {/* Submit button */}
            <button
              type="submit"
              disabled={isSubmitting}
              style={{
                width: '100%',
                padding: '0.75rem',
                backgroundColor: isSubmitting ? '#90caf9' : '#1976d2',
                color: '#fff',
                border: 'none',
                borderRadius: '4px',
                fontSize: '1rem',
                fontWeight: 600,
                cursor: isSubmitting ? 'not-allowed' : 'pointer',
              }}
            >
              {isSubmitting ? 'Aguarde…' : 'Analisar'}
            </button>
          </form>
        </div>
      </main>

      {/* Spinner keyframe */}
      <style>{`
        @keyframes spin {
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  )
}

export default UploadPage
