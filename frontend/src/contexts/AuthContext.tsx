import React, { createContext, useContext, useState, useCallback } from 'react'
import { Navigate } from 'react-router-dom'

interface AuthContextValue {
  user: string | null
  token: string | null
  login: (token: string) => void
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const [token, setToken] = useState<string | null>(
    () => localStorage.getItem('auth_token'),
  )
  // Derive a minimal user identifier from the token presence
  const [user, setUser] = useState<string | null>(
    () => (localStorage.getItem('auth_token') ? 'authenticated' : null),
  )

  const login = useCallback((newToken: string) => {
    localStorage.setItem('auth_token', newToken)
    setToken(newToken)
    setUser('authenticated')
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem('auth_token')
    setToken(null)
    setUser(null)
  }, [])

  return (
    <AuthContext.Provider value={{ user, token, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = (): AuthContextValue => {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}

/**
 * Wraps a route and redirects to /login when the user is not authenticated.
 */
export const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { token } = useAuth()
  if (!token) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}
