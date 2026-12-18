import React from 'react'
import { createRoot } from 'react-dom/client'

import App from './App'
import './index.css'
import './styles/environments.css'
import { AuthProvider } from './hooks/useAuth'
import { ThemeProvider } from './context/ThemeContext'
import { GhostInteractionsProvider } from './hooks/useGhostInteractions'

const container = document.getElementById('root')!
createRoot(container).render(
  <React.StrictMode>
    <ThemeProvider>
      <AuthProvider>
        <GhostInteractionsProvider>
          <App />
        </GhostInteractionsProvider>
      </AuthProvider>
    </ThemeProvider>
  </React.StrictMode>
)
