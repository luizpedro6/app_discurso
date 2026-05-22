import axios, { AxiosError, AxiosRequestConfig } from 'axios'

const MAX_RETRIES = 3
const BASE_BACKOFF_MS = 500

const apiClient = axios.create({
  baseURL: '/api',
})

// Request interceptor — attach JWT from localStorage
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('auth_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers['Authorization'] = `Bearer ${token}`
  }
  return config
})

// Response interceptor — redirect on 401, retry on network errors
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as AxiosRequestConfig & { _retryCount?: number }

    // Redirect to login on 401 Unauthorized
    if (error.response?.status === 401) {
      localStorage.removeItem('auth_token')
      window.location.href = '/login'
      return Promise.reject(error)
    }

    // Retry on network errors (no response received)
    if (!error.response) {
      config._retryCount = config._retryCount ?? 0

      if (config._retryCount < MAX_RETRIES) {
        config._retryCount += 1
        const delay = BASE_BACKOFF_MS * Math.pow(2, config._retryCount - 1)
        await new Promise((resolve) => setTimeout(resolve, delay))
        return apiClient(config)
      }
    }

    return Promise.reject(error)
  },
)

export default apiClient
