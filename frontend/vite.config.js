import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Hosted production is demo-only, even if Preview settings were copied.
  define: process.env.VERCEL_ENV === 'production'
    ? { 'import.meta.env.VITE_FIREBASE_API_KEY': 'undefined' }
    : {},
})
