import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { ShopSessionProvider } from './context/ShopSessionContext'
import { Dashboard } from './pages/Dashboard'
import { Inventory } from './pages/Inventory'
import { Khata } from './pages/Khata'
import { Pending } from './pages/Pending'
import { Reports } from './pages/Reports'
import { Settings } from './pages/Settings'
import { Voice } from './pages/Voice'
import { Login } from './pages/Login'

function App() {
  return (
    <BrowserRouter>
      <ShopSessionProvider>
        <Routes>
          <Route path="login" element={<Login />} />
          <Route element={<Layout />}>
            <Route index element={<Dashboard />} />
            <Route path="voice" element={<Voice />} />
            <Route path="pending" element={<Pending />} />
            <Route path="khata" element={<Khata />} />
            <Route path="inventory" element={<Inventory />} />
            <Route path="reports" element={<Reports />} />
            <Route path="settings" element={<Settings />} />
          </Route>
        </Routes>
      </ShopSessionProvider>
    </BrowserRouter>
  )
}

export default App
