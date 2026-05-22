import { useEffect, useState, useCallback } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'
import apiClient from '../api/client'
import { useAuth } from '../contexts/AuthContext'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type AnalysisStatus = 'pending' | 'processing' | 'completed' | 'failed'
type MediaType = 'video' | 'audio'

interface AnalysisListItem {
  id: string
  media_type: MediaType
  original_filename: string
  overall_score: number | null
  status: AnalysisStatus
  created_at: string
}

interface EvolutionPoint {
  analysis_id: string
  created_at: string
  overall_score: number | null
  posture_score: number | null
  speech_score: number | null
  language_score: number | null
  content_score: number | null
}

interface EvolutionResponse {
  analyses: EvolutionPoint[]
  message: string | null
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const STATUS_LABELS: Record<AnalysisStatus, string> = {
  pending: 'Aguardando',
  processing: 'Processando',
  completed: 'Concluída',
  failed: 'Falhou',
}

const STATUS_COLORS: Record<AnalysisStatus, string> = {
  pending: '#f57c00',
  processing: '#1976d2',
  completed: '#2e7d32',
  failed: '#c62828',
}

const STATUS_BG: Record<AnalysisStatus, string> = {
  pending: '#fff3e0',
  processing: '#e3f2fd',
  completed: '#e8f5e9',
  failed: '#ffebee',
}

const DIMENSION_LINES = [
  { key: 'overall_score', label: 'Geral', color: '#1976d2' },
  { key: 'posture_score', label: 'Postura', color: '#7b1fa2' },
  { key: 'speech_score', label: 'Fala', color: '#f57c00' },
  { key: 'language_score', label: 'Linguagem', color: '#2e7d32' },
  { key: 'content_score', label: 'Conteúdo', color: '#c62828' },
]

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatDateShort(iso: string): string {
  return new Date(iso).toLocaleDateString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
  })
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

const HistoryPage = () => {
  const { logout } = useAuth()
  const navigate = useNavigate()

  const [analyses, setAnalyses] = useState<AnalysisListItem[]>([])
  const [evolution, setEvolution] = useState<EvolutionResponse | null>(null)
  const [loadingList, setLoadingList] = useState(true)
  const [loadingEvolution, setLoadingEvolution] = useState(true)
  const [listError, setListError] = useState<string | null>(null)
  const [evolutionError, setEvolutionError] = useState<string | null>(null)

  // Fetch list of analyses
  const fetchAnalyses = useCallback(async () => {
    setLoadingList(true)
    setListError(null)
    try {
      const res = await apiClient.get<AnalysisListItem[]>('/analyses')
      setAnalyses(res.data)
    } catch {
      setListError('Não foi possível carregar o histórico. Tente novamente.')
    } finally {
      setLoadingList(false)
    }
  }, [])

  // Fetch evolution data
  const fetchEvolution = useCallback(async () => {
    setLoadingEvolution(true)
    setEvolutionError(null)
    try {
      const res = await apiClient.get<EvolutionResponse>('/analyses/evolution')
      setEvolution(res.data)
    } catch {
      setEvolutionError('Não foi possível carregar o gráfico de evolução.')
    } finally {
      setLoadingEvolution(false)
    }
  }, [])

  useEffect(() => {
    fetchAnalyses()
    fetchEvolution()
  }, [fetchAnalyses, fetchEvolution])

  // Delete an analysis with confirmation
  const handleDelete = async (id: string, filename: string) => {
    const confirmed = window.confirm(
      `Deseja excluir a análise "${filename}"? Esta ação não pode ser desfeita.`,
    )
    if (!confirmed) return

    try {
      await apiClient.delete(`/analyses/${id}`)
      // Refresh both list and evolution after deletion
      await Promise.all([fetchAnalyses(), fetchEvolution()])
    } catch {
      alert('Não foi possível excluir a análise. Tente novamente.')
    }
  }

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  // Prepare chart data — map ISO dates to short labels
  const chartData = (evolution?.analyses ?? []).map((point) => ({
    ...point,
    label: formatDateShort(point.created_at),
  }))

  return (
    <div
      style={{
        minHeight: '100vh',
        backgroundColor: '#f5f5f5',
        fontFamily: 'sans-serif',
      }}
    >
      {/* ------------------------------------------------------------------ */}
      {/* Header                                                               */}
      {/* ------------------------------------------------------------------ */}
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
          to="/upload"
          style={{
            color: '#fff',
            textDecoration: 'none',
            fontWeight: 600,
            fontSize: '0.95rem',
          }}
        >
          Nova análise
        </Link>
        <span style={{ fontWeight: 700, fontSize: '1.05rem' }}>
          Histórico de análises
        </span>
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

      {/* ------------------------------------------------------------------ */}
      {/* Main content                                                         */}
      {/* ------------------------------------------------------------------ */}
      <main style={{ padding: '2rem 1rem', maxWidth: '900px', margin: '0 auto' }}>

        {/* ---------------------------------------------------------------- */}
        {/* Evolution chart section                                           */}
        {/* ---------------------------------------------------------------- */}
        <section
          style={{
            backgroundColor: '#fff',
            borderRadius: '8px',
            boxShadow: '0 2px 8px rgba(0,0,0,0.10)',
            padding: '1.5rem',
            marginBottom: '2rem',
          }}
        >
          <h2 style={{ fontSize: '1.2rem', marginBottom: '1rem', marginTop: 0 }}>
            Evolução das pontuações
          </h2>

          {loadingEvolution && (
            <p style={{ color: '#666', fontSize: '0.9rem' }}>
              Carregando gráfico…
            </p>
          )}

          {!loadingEvolution && evolutionError && (
            <p
              role="alert"
              style={{ color: '#c62828', fontSize: '0.9rem' }}
            >
              {evolutionError}
            </p>
          )}

          {!loadingEvolution && !evolutionError && evolution?.message !== null && (
            <p
              style={{
                backgroundColor: '#e3f2fd',
                color: '#0d47a1',
                padding: '0.75rem 1rem',
                borderRadius: '4px',
                fontSize: '0.9rem',
                margin: 0,
              }}
            >
              {evolution?.message}
            </p>
          )}

          {!loadingEvolution &&
            !evolutionError &&
            evolution?.message === null &&
            chartData.length > 0 && (
              <ResponsiveContainer width="100%" height={300}>
                <LineChart
                  data={chartData}
                  margin={{ top: 5, right: 20, left: 0, bottom: 5 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e0e0e0" />
                  <XAxis
                    dataKey="label"
                    tick={{ fontSize: 12 }}
                    stroke="#999"
                  />
                  <YAxis
                    domain={[0, 100]}
                    tick={{ fontSize: 12 }}
                    stroke="#999"
                    tickFormatter={(v: number) => `${v}`}
                  />
                  <Tooltip
                    formatter={(value: number, name: string) => [
                      `${value}`,
                      name,
                    ]}
                    labelFormatter={(label: string) => `Data: ${label}`}
                  />
                  <Legend />
                  {DIMENSION_LINES.map(({ key, label, color }) => (
                    <Line
                      key={key}
                      type="monotone"
                      dataKey={key}
                      name={label}
                      stroke={color}
                      strokeWidth={2}
                      dot={{ r: 4 }}
                      activeDot={{ r: 6 }}
                      connectNulls
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            )}
        </section>

        {/* ---------------------------------------------------------------- */}
        {/* Analyses list section                                             */}
        {/* ---------------------------------------------------------------- */}
        <section
          style={{
            backgroundColor: '#fff',
            borderRadius: '8px',
            boxShadow: '0 2px 8px rgba(0,0,0,0.10)',
            padding: '1.5rem',
          }}
        >
          <h2 style={{ fontSize: '1.2rem', marginBottom: '1rem', marginTop: 0 }}>
            Análises realizadas
          </h2>

          {loadingList && (
            <p style={{ color: '#666', fontSize: '0.9rem' }}>
              Carregando histórico…
            </p>
          )}

          {!loadingList && listError && (
            <p role="alert" style={{ color: '#c62828', fontSize: '0.9rem' }}>
              {listError}
            </p>
          )}

          {!loadingList && !listError && analyses.length === 0 && (
            <div
              style={{
                textAlign: 'center',
                padding: '2rem 1rem',
                color: '#555',
              }}
            >
              <p style={{ marginBottom: '0.75rem', fontSize: '1rem' }}>
                Você ainda não realizou nenhuma análise.
              </p>
              <Link
                to="/upload"
                style={{
                  display: 'inline-block',
                  backgroundColor: '#1976d2',
                  color: '#fff',
                  padding: '0.6rem 1.4rem',
                  borderRadius: '4px',
                  textDecoration: 'none',
                  fontWeight: 600,
                  fontSize: '0.95rem',
                }}
              >
                Fazer primeiro upload
              </Link>
            </div>
          )}

          {!loadingList && !listError && analyses.length > 0 && (
            <ul
              style={{
                listStyle: 'none',
                margin: 0,
                padding: 0,
                display: 'flex',
                flexDirection: 'column',
                gap: '0.75rem',
              }}
            >
              {analyses.map((analysis) => (
                <li
                  key={analysis.id}
                  style={{
                    border: '1px solid #e0e0e0',
                    borderRadius: '6px',
                    padding: '0.9rem 1rem',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.75rem',
                    flexWrap: 'wrap',
                  }}
                >
                  {/* Media type badge */}
                  <span
                    aria-label={`Tipo: ${analysis.media_type === 'video' ? 'Vídeo' : 'Áudio'}`}
                    style={{
                      display: 'inline-block',
                      padding: '0.2rem 0.55rem',
                      borderRadius: '4px',
                      fontSize: '0.75rem',
                      fontWeight: 700,
                      backgroundColor:
                        analysis.media_type === 'video' ? '#e3f2fd' : '#f3e5f5',
                      color:
                        analysis.media_type === 'video' ? '#1565c0' : '#6a1b9a',
                      flexShrink: 0,
                    }}
                  >
                    {analysis.media_type === 'video' ? '🎬 Vídeo' : '🎵 Áudio'}
                  </span>

                  {/* Filename + date */}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <Link
                      to={`/analyses/${analysis.id}`}
                      style={{
                        color: '#1976d2',
                        textDecoration: 'none',
                        fontWeight: 600,
                        fontSize: '0.95rem',
                        display: 'block',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {analysis.original_filename}
                    </Link>
                    <span
                      style={{
                        fontSize: '0.8rem',
                        color: '#777',
                        display: 'block',
                        marginTop: '0.15rem',
                      }}
                    >
                      {formatDate(analysis.created_at)}
                    </span>
                  </div>

                  {/* Overall score */}
                  <div
                    style={{
                      textAlign: 'center',
                      minWidth: '52px',
                      flexShrink: 0,
                    }}
                  >
                    {analysis.overall_score !== null ? (
                      <>
                        <span
                          style={{
                            fontSize: '1.25rem',
                            fontWeight: 700,
                            color: '#1976d2',
                          }}
                        >
                          {analysis.overall_score}
                        </span>
                        <span
                          style={{
                            fontSize: '0.7rem',
                            color: '#888',
                            display: 'block',
                          }}
                        >
                          /100
                        </span>
                      </>
                    ) : (
                      <span style={{ fontSize: '0.8rem', color: '#aaa' }}>—</span>
                    )}
                  </div>

                  {/* Status badge */}
                  <span
                    style={{
                      display: 'inline-block',
                      padding: '0.2rem 0.6rem',
                      borderRadius: '4px',
                      fontSize: '0.78rem',
                      fontWeight: 600,
                      backgroundColor: STATUS_BG[analysis.status],
                      color: STATUS_COLORS[analysis.status],
                      flexShrink: 0,
                    }}
                  >
                    {STATUS_LABELS[analysis.status]}
                  </span>

                  {/* Delete button */}
                  <button
                    onClick={() =>
                      handleDelete(analysis.id, analysis.original_filename)
                    }
                    aria-label={`Excluir análise ${analysis.original_filename}`}
                    style={{
                      background: 'transparent',
                      border: '1px solid #e57373',
                      color: '#c62828',
                      padding: '0.3rem 0.65rem',
                      borderRadius: '4px',
                      cursor: 'pointer',
                      fontSize: '0.82rem',
                      flexShrink: 0,
                    }}
                  >
                    Excluir
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>
    </div>
  )
}

export default HistoryPage
