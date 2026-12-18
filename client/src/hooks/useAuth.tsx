import React, { createContext, useContext, useState, useEffect } from 'react'
import { api, AUTH_EXPIRED_EVENT, getToken as readToken } from '../lib/api'

type User = { id: string; email: string; avatarUrl?: string; nickname?: string } | null

type AuthContextType = {
  user: User
  login: (email: string, password: string) => Promise<any>
  signup: (email: string, password: string) => Promise<any>
  logout: () => void
  getToken: () => string | null
  updateAvatar: (avatarUrl: string) => Promise<any>
  updateNickname: (nickname: string) => Promise<any>
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User>(() => {
    try {
      const raw = localStorage.getItem('haunted_user')
      return raw ? JSON.parse(raw) : null
    } catch { return null }
  })

  const getToken = readToken

  const saveToken = (token: string, userObj?: User) => {
    localStorage.setItem('jwt', token)
    if (userObj) localStorage.setItem('haunted_user', JSON.stringify(userObj))
    setUser(userObj || user)
  }

  const logout = () => {
    const token = readToken()
    const currentUserId = user?.id
    if (token) {
      api.post('/api/auth/logout').catch(() => {
        /* best-effort server logout */
      })
    }
    localStorage.removeItem('jwt')
    localStorage.removeItem('authToken')
    localStorage.removeItem('haunted_user')
    if (currentUserId) localStorage.removeItem(`haunted_session_id:${currentUserId}`)
    localStorage.removeItem('haunted_session_id:guest')
    setUser(null)
  }

  const login = async (email: string, password: string) => {
    const data = await api.post('/api/auth/login', { email: email.trim(), password })
    saveToken(data.token, data.user)
    return data
  }

  const signup = async (email: string, password: string) => {
    const data = await api.post('/api/auth/signup', { email: email.trim(), password })
    saveToken(data.token, data.user)
    return data
  }

  const saveUser = (updatedUser: NonNullable<User>) => {
    setUser(updatedUser)
    localStorage.setItem('haunted_user', JSON.stringify(updatedUser))
  }

  // Update avatar
  const updateAvatar = async (avatarUrl: string) => {
    if (!user) throw new Error('Not logged in')
    const data = await api.post('/api/auth/avatar', { userId: user.id, avatarUrl })
    saveUser({ ...user, avatarUrl })
    return data
  }

  // Update nickname
  const updateNickname = async (nickname: string) => {
    if (!user) throw new Error('Not logged in')
    const data = await api.post('/api/auth/nickname', { userId: user.id, nickname })
    saveUser({ ...user, nickname })
    return data
  }

  // On load, check the saved login with the server. A token it no longer accepts
  // (expired, or issued by the old Node server) makes the API client sign out.
  useEffect(() => {
    if (!readToken()) return
    api.get('/api/auth/me')
      .then(me => {
        if (!me?.id) return
        setUser(prev => {
          const fresh = { ...(prev || {}), ...me }
          localStorage.setItem('haunted_user', JSON.stringify(fresh))
          return fresh
        })
      })
      .catch(() => {
        // offline or server down: keep the saved session for now
      })
  }, [])

  // keep user in sync if another tab changes localStorage
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === 'haunted_user') {
        try { setUser(e.newValue ? JSON.parse(e.newValue) : null) } catch { setUser(null) }
      }
    }
    // the API client signs the user out when the server rejects their saved token
    const onExpired = () => setUser(null)
    window.addEventListener('storage', onStorage)
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired)
    return () => {
      window.removeEventListener('storage', onStorage)
      window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired)
    }
  }, [])

  return (
    <AuthContext.Provider value={{ user, login, signup, logout, getToken, updateAvatar, updateNickname }}>
      {children}
    </AuthContext.Provider>
  )
}

export default function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
