import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import { Toaster } from 'sonner'
import App from './App'
import { AuthProvider, useAuth } from './lib/auth'
import { SignedOut } from './pages/Auth'
import StudentSpace from './pages/StudentSpace'
import './index.css'

/** A student has their own small app; the teachers' one is never mounted for them. */
function Home() {
  return useAuth().state.user?.role === 'student' ? <StudentSpace /> : <App />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <AuthProvider signedOut={(st, refresh) => <SignedOut needsSetup={!!st.needs_setup} refresh={refresh} />}>
        <Home />
      </AuthProvider>
      <Toaster richColors position="bottom-right" />
    </HashRouter>
  </StrictMode>,
)
