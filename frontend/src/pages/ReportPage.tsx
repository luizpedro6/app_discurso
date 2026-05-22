import { useState, useEffect, useCallback, useRef } from 'react'
import { useParams, Link } from 'react-router-dom'
import apiClient from '../api/client'

// ─── Types ────────────────────────────────────────────────────────────────────

interface AnalysisStatus {
  id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  media_type: 'video' | 'audio'
  original_filename?: string
  error_message?: string | null
}

interface Recommendation {
  text: string
  aspect?: string
  timestamp?: string
}

interface PostureResult {
  score: number
  visible_ratio?: number
  is_partial?: boolean
  recommendations?: Recommendation[]
}

interface SpeechResult {
  score: number
  speech_rate_wpm?: number
  speech_rate_classification?: string
  recommendations?: Recommendation[]
}

interface LanguageResult {
  score: number
  transcription_word_count?: number
  recommendations?: Recommendation[]
}

interface ContentResult {
  score: number
  has_introduction?: boolean
  has_development?: boolean
  has_conclusion?: boolean
  recommendations?: Recommendation[]
}

interface ExecutiveSummary {
  strengths: string[]
  improvements: string[]
}

interface ReportData {
  overall_score: number
  posture_score: number | null
  speech_score: number | null
  language_score: number | null
  content_score: number | null
  executive_summary: ExecutiveSummary
  posture_result: PostureResult | null
  speech_result: SpeechResult | null
  language_result: LanguageResult | null
  content_result: ContentResult | null
  transcription: string | null
  omitted_dimensions: string[]
  media_type?: 'video' | 'audio'
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

const scoreColor = (score: number | null): string => {
  if (score === null) return '#9e9e9e'
  if (score >= 80) return '#2e7d32'
  if (score >= 60) return '#f57c00'
  return '#c62828'
}

const scoreLabel = (score: number | null): string => {
  if (score === null) return 'N/A'
  return String(score)
}

// ─── Sub-components ───────────────────────────────────────────────────────────

const ScoreCard = ({
  label,
  score,
  omitted,
}: {
  label: string
  score: number | null
  omitted?: boolean
}) => (
  <div
    style={{
      backgroundColor: '#fff',
      border: '1px solid #e0e0e0',
      borderRadius: '8px',
      padding: '1rem',
      textAlign: 'center',
      flex: '1 1 140px',
      minWidth: '120px',
    }}
  >
    <div
      style={{
        fontSize: '2rem',
        fontWeight: 700,
        color: scoreColor(score),
        lineHeight: 1.1,
      }}
    >
      {scoreLabel(score)}
    </div>
    <div
      style={{
        fontSize: '0.85rem',
        color: '#555',
        marginTop: '0.35rem',
        fontWeight: 600,
      }}
    >
      {label}
    </div>
    {omitted && (
      <div
        style={{
          fontSize: '0.75rem',
          color: '#888',
          marginTop: '0.25rem',
          fontStyle: 'italic',
        }}
      >
        não disponível
      </div>
    )}
  </div>
)

const DimensionSection = ({
  title,
  result,
}: {
  title: string
  result: { score: number; recommendations?: Recommendation[] } | null
}) => {
  if (!result) return null
  return (
    <section style={{ marginBottom: '1.5rem' }}>
      <h3
        style={{
          fontSize: '1rem',
          fontWeight: 700,
          marginBottom: '0.5rem',
          color: '#1976d2',
          borderBottom: '2px solid #e3f2fd',
          paddingBottom: '0.25rem',
        }}
      >
        {title}
      </h3>
      {result.recommendations && result.recommendations.length > 0 ? (
        <ul style={{ paddingLeft: '1.25rem', margin: 0 }}>
          {result.recommendations.map((rec, i) => (
            <li key={i} style={{ marginBottom: '0.4rem', fontSize: '0.9rem', color: '#333' }}>
              {rec.timestamp && (
                <span
                  style={{
                    fontFamily: 'monospace',
                    backgroundColor: '#f5f5f5',
                    padding: '0 4px',
                    borderRadius: '3px',
                    marginRight: '6px',
                    fontSize: '0.8rem',
                    color: '#555',
                  }}
                >
                  {rec.timestamp}
                </span>
              )}
              {rec.text}
            </li>
          ))}
        </ul>
      ) : (
        <p style={{ fontSize: '0.9rem', color: '#777', margin: 0 }}>
          Nenhuma recomendação disponível.
        </p>
      )}
    </section>
  )
}

// ─── Main Component ───────────────────────────────────────────────────────────

const ReportPage = () => {
  const { id } = useParams<{ id: string }>()

  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatus | null>(null)
  const [report, setReport] = useState<ReportData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [transcriptionOpen, setTranscriptionOpen] = useState(false)

  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const stopPolling = useCallback(() => {
    if (pollingRef.current !== null) {
      clearInterval(pollingRef.current)
      pollingRef.current = null
    }
  }, [])

  const fetchReport = useCallback(async () => {
    if (!id) return
    try {
      const res = await apiClient.get<ReportData>(`/analyses/${id}/report/json`)
      setReport(res.data)
    } catch {
      setError('Não foi possível carregar o relatório. Tente recarregar a página.')
    }
  }, [id])

  const checkStatus = useCallback(async () => {
    if (!id) return
    try {
      const res = await apiClient.get<AnalysisStatus>(`/analyses/${id}`)
      setAnalysisStatus(res.data)

      if (res.data.status === 'completed') {
        stopPolling()
        await fetchReport()
      } else if (res.data.status === 'failed') {
        stopPolling()
        setError(res.data.error_message ?? 'A análise falhou. Tente novamente.')
      }
    } catch {
      setError('Não foi possível verificar o status da análise.')
      stopPolling()
    }
  }, [id, stopPolling, fetchReport])

  useEffect(() => {
    checkStatus()
    return () => stopPolling()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (
      analysisStatus &&
      analysisStatus.status !== 'completed' &&
      analysisStatus.status !== 'failed' &&
      pollingRef.current === null
    ) {
      pollingRef.current = setInterval(checkStatus, 3000)
    }
  }, [analysisStatus, checkStatus])

  // ── Download helpers ──────────────────────────────────────────────────────

  const handleDownloadPdf = () => {
    if (!id) return
    const token = localStorage.getItem('auth_token')
    const url = `/api/analyses/${id}/report/pdf`
    // Create a temporary anchor with auth header workaround via fetch + blob
    fetch(url, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((r) => {
        if (!r.ok) throw new Error('Falha ao baixar PDF')
        return r.blob()
      })
      .then((blob) => {
        const blobUrl = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = blobUrl
        a.download = `relatorio-${id}.pdf`
        a.click()
        URL.revokeObjectURL(blobUrl)
      })
      .catch(() => setError('Não foi possível baixar o PDF.'))
  }

  const handleDownloadJson = () => {
    if (!report) return
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const blobUrl = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = blobUrl
    a.download = `relatorio-${id}.json`
    a.click()
    URL.revokeObjectURL(blobUrl)
  }

  // ── Render states ─────────────────────────────────────────────────────────

  const isAudioMode =
    (analysisStatus?.media_type === 'audio') ||
    (report?.media_type === 'audio') ||
    (report?.omitted_dimensions?.includes('posture'))

  if (error) {
    return (
      <div style={{ minHeight: '100vh', backgroundColor: '#f5f5f5', fontFamily: 'sans-serif' }}>
        <PageHeader />
        <main style={{ display: 'flex', justifyContent: 'center', padding: '2rem 1rem' }}>
          <div
            style={{
              backgroundColor: '#fff',
              padding: '2rem',
              borderRadius: '8px',
              boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
              maxWidth: '600px',
              width: '100%',
            }}
          >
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
              {error}
            </div>
            <NavLinks />
          </div>
        </main>
      </div>
    )
  }

  if (!analysisStatus || analysisStatus.status === 'pending' || analysisStatus.status === 'processing') {
    return (
      <div style={{ minHeight: '100vh', backgroundColor: '#f5f5f5', fontFamily: 'sans-serif' }}>
        <PageHeader />
        <main style={{ display: 'flex', justifyContent: 'center', padding: '2rem 1rem' }}>
          <div
            style={{
              backgroundColor: '#fff',
              padding: '2rem',
              borderRadius: '8px',
              boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
              maxWidth: '600px',
              width: '100%',
              textAlign: 'center',
            }}
          >
            <div
              style={{
                display: 'inline-block',
                width: '40px',
                height: '40px',
                border: '4px solid #e0e0e0',
                borderTopColor: '#1976d2',
                borderRadius: '50%',
                animation: 'spin 0.9s linear infinite',
                marginBottom: '1rem',
              }}
            />
            <p style={{ fontSize: '1rem', color: '#333', margin: '0 0 0.5rem' }}>
              {analysisStatus?.status === 'processing'
                ? 'Análise em andamento…'
                : 'Aguardando início da análise…'}
            </p>
            <p style={{ fontSize: '0.85rem', color: '#777', margin: 0 }}>
              Esta página atualiza automaticamente a cada 3 segundos.
            </p>
          </div>
        </main>
        <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    )
  }

  if (!report) {
    return (
      <div style={{ minHeight: '100vh', backgroundColor: '#f5f5f5', fontFamily: 'sans-serif' }}>
        <PageHeader />
        <main style={{ display: 'flex', justifyContent: 'center', padding: '2rem 1rem' }}>
          <div
            style={{
              backgroundColor: '#fff',
              padding: '2rem',
              borderRadius: '8px',
              boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
              maxWidth: '600px',
              width: '100%',
              textAlign: 'center',
            }}
          >
            <p style={{ color: '#555' }}>Carregando relatório…</p>
          </div>
        </main>
      </div>
    )
  }

  // ── Full report view ──────────────────────────────────────────────────────

  return (
    <div style={{ minHeight: '100vh', backgroundColor: '#f5f5f5', fontFamily: 'sans-serif' }}>
      <PageHeader />

      <main style={{ display: 'flex', justifyContent: 'center', padding: '2rem 1rem' }}>
        <div
          style={{
            backgroundColor: '#fff',
            padding: '2rem',
            borderRadius: '8px',
            boxShadow: '0 2px 8px rgba(0,0,0,0.12)',
            width: '100%',
            maxWidth: '760px',
          }}
        >
          {/* Audio mode banner */}
          {isAudioMode && (
            <div
              role="note"
              style={{
                backgroundColor: '#fff8e1',
                border: '1px solid #ffe082',
                color: '#5d4037',
                padding: '0.65rem 1rem',
                borderRadius: '6px',
                marginBottom: '1.5rem',
                fontSize: '0.88rem',
                display: 'flex',
                alignItems: 'center',
                gap: '0.5rem',
              }}
            >
              <span style={{ fontSize: '1.1rem' }}>🎙️</span>
              <span>
                <strong>Modo Áudio</strong> — análise realizada sem trilha visual. A dimensão de
                postura corporal não foi avaliada.
              </span>
            </div>
          )}

          {/* Overall score */}
          <div style={{ textAlign: 'center', marginBottom: '2rem' }}>
            <div style={{ fontSize: '0.9rem', color: '#666', marginBottom: '0.25rem' }}>
              Pontuação geral
            </div>
            <div
              style={{
                fontSize: '4rem',
                fontWeight: 800,
                color: scoreColor(report.overall_score),
                lineHeight: 1,
              }}
            >
              {report.overall_score}
            </div>
            <div style={{ fontSize: '0.85rem', color: '#888', marginTop: '0.25rem' }}>
              de 100
            </div>
          </div>

          {/* Dimension score cards */}
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '0.75rem',
              marginBottom: '2rem',
            }}
          >
            {isAudioMode ? (
              <ScoreCard label="Postura" score={null} omitted />
            ) : (
              <ScoreCard label="Postura" score={report.posture_score} />
            )}
            <ScoreCard label="Discurso" score={report.speech_score} />
            <ScoreCard label="Linguagem" score={report.language_score} />
            <ScoreCard label="Conteúdo" score={report.content_score} />
          </div>

          {/* Executive summary */}
          {report.executive_summary && (
            <section style={{ marginBottom: '2rem' }}>
              <h2
                style={{
                  fontSize: '1.1rem',
                  fontWeight: 700,
                  marginBottom: '1rem',
                  color: '#212121',
                }}
              >
                Resumo executivo
              </h2>
              <div
                style={{
                  display: 'flex',
                  gap: '1rem',
                  flexWrap: 'wrap',
                }}
              >
                {/* Strengths */}
                <div
                  style={{
                    flex: '1 1 260px',
                    backgroundColor: '#f1f8e9',
                    border: '1px solid #c5e1a5',
                    borderRadius: '6px',
                    padding: '1rem',
                  }}
                >
                  <div
                    style={{
                      fontWeight: 700,
                      fontSize: '0.9rem',
                      color: '#2e7d32',
                      marginBottom: '0.5rem',
                    }}
                  >
                    ✅ Pontos fortes
                  </div>
                  {report.executive_summary.strengths?.length > 0 ? (
                    <ul style={{ paddingLeft: '1.1rem', margin: 0 }}>
                      {report.executive_summary.strengths.map((s, i) => (
                        <li key={i} style={{ fontSize: '0.88rem', color: '#333', marginBottom: '0.3rem' }}>
                          {s}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p style={{ fontSize: '0.88rem', color: '#777', margin: 0 }}>
                      Nenhum ponto forte identificado.
                    </p>
                  )}
                </div>

                {/* Improvements */}
                <div
                  style={{
                    flex: '1 1 260px',
                    backgroundColor: '#fff3e0',
                    border: '1px solid #ffcc80',
                    borderRadius: '6px',
                    padding: '1rem',
                  }}
                >
                  <div
                    style={{
                      fontWeight: 700,
                      fontSize: '0.9rem',
                      color: '#e65100',
                      marginBottom: '0.5rem',
                    }}
                  >
                    🔧 Áreas de melhoria
                  </div>
                  {report.executive_summary.improvements?.length > 0 ? (
                    <ul style={{ paddingLeft: '1.1rem', margin: 0 }}>
                      {report.executive_summary.improvements.map((s, i) => (
                        <li key={i} style={{ fontSize: '0.88rem', color: '#333', marginBottom: '0.3rem' }}>
                          {s}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p style={{ fontSize: '0.88rem', color: '#777', margin: 0 }}>
                      Nenhuma área de melhoria identificada.
                    </p>
                  )}
                </div>
              </div>
            </section>
          )}

          {/* Dimension feedback sections */}
          <section style={{ marginBottom: '2rem' }}>
            <h2
              style={{
                fontSize: '1.1rem',
                fontWeight: 700,
                marginBottom: '1rem',
                color: '#212121',
              }}
            >
              Feedback por dimensão
            </h2>

            {!isAudioMode && report.posture_result && (
              <DimensionSection title="Postura corporal" result={report.posture_result} />
            )}
            {report.speech_result && (
              <DimensionSection title="Discurso e oratória" result={report.speech_result} />
            )}
            {report.language_result && (
              <DimensionSection title="Linguagem" result={report.language_result} />
            )}
            {report.content_result && (
              <DimensionSection title="Conteúdo" result={report.content_result} />
            )}

            {!report.posture_result &&
              !report.speech_result &&
              !report.language_result &&
              !report.content_result && (
                <p style={{ color: '#777', fontSize: '0.9rem' }}>
                  Nenhum feedback detalhado disponível.
                </p>
              )}
          </section>

          {/* Transcription (collapsible) */}
          {report.transcription && (
            <section style={{ marginBottom: '2rem' }}>
              <button
                onClick={() => setTranscriptionOpen((o) => !o)}
                style={{
                  background: 'none',
                  border: 'none',
                  cursor: 'pointer',
                  fontSize: '1rem',
                  fontWeight: 700,
                  color: '#1976d2',
                  padding: 0,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                }}
                aria-expanded={transcriptionOpen}
              >
                <span style={{ fontSize: '0.85rem' }}>{transcriptionOpen ? '▼' : '▶'}</span>
                Transcrição
              </button>
              {transcriptionOpen && (
                <textarea
                  readOnly
                  value={report.transcription}
                  rows={10}
                  style={{
                    marginTop: '0.75rem',
                    width: '100%',
                    padding: '0.75rem',
                    border: '1px solid #ddd',
                    borderRadius: '4px',
                    fontSize: '0.85rem',
                    fontFamily: 'monospace',
                    resize: 'vertical',
                    backgroundColor: '#fafafa',
                    color: '#333',
                    boxSizing: 'border-box',
                  }}
                />
              )}
            </section>
          )}

          {/* Export buttons */}
          <section style={{ marginBottom: '2rem' }}>
            <h2
              style={{
                fontSize: '1rem',
                fontWeight: 700,
                marginBottom: '0.75rem',
                color: '#212121',
              }}
            >
              Exportar relatório
            </h2>
            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
              <button
                onClick={handleDownloadPdf}
                style={{
                  padding: '0.6rem 1.2rem',
                  backgroundColor: '#1976d2',
                  color: '#fff',
                  border: 'none',
                  borderRadius: '4px',
                  cursor: 'pointer',
                  fontSize: '0.9rem',
                  fontWeight: 600,
                }}
              >
                📄 Baixar PDF
              </button>
              <button
                onClick={handleDownloadJson}
                style={{
                  padding: '0.6rem 1.2rem',
                  backgroundColor: '#fff',
                  color: '#1976d2',
                  border: '1px solid #1976d2',
                  borderRadius: '4px',
                  cursor: 'pointer',
                  fontSize: '0.9rem',
                  fontWeight: 600,
                }}
              >
                {'{ }'} Baixar JSON
              </button>
            </div>
          </section>

          {/* Navigation */}
          <NavLinks />
        </div>
      </main>

      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  )
}

// ─── Shared layout pieces ─────────────────────────────────────────────────────

const PageHeader = () => (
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
    <span style={{ fontWeight: 700, fontSize: '1rem' }}>Relatório de análise</span>
    <div style={{ display: 'flex', gap: '1rem' }}>
      <Link
        to="/history"
        style={{ color: '#fff', textDecoration: 'none', fontSize: '0.9rem' }}
      >
        Histórico
      </Link>
      <Link
        to="/upload"
        style={{ color: '#fff', textDecoration: 'none', fontSize: '0.9rem' }}
      >
        Nova análise
      </Link>
    </div>
  </header>
)

const NavLinks = () => (
  <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap' }}>
    <Link
      to="/history"
      style={{
        color: '#1976d2',
        textDecoration: 'none',
        fontSize: '0.9rem',
        fontWeight: 600,
      }}
    >
      ← Ver histórico
    </Link>
    <Link
      to="/upload"
      style={{
        color: '#1976d2',
        textDecoration: 'none',
        fontSize: '0.9rem',
        fontWeight: 600,
      }}
    >
      + Nova análise
    </Link>
  </div>
)

export default ReportPage
