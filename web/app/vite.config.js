import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'

// Build thành một file web/dist/index.html để API Python phục vụ trực tiếp.
export default defineConfig({
  plugins: [react(), viteSingleFile()],
  build: { outDir: '../dist', emptyOutDir: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
})
