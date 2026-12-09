/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
    // deterministische Uhrzeiten für die Datums-Tests
    env: { TZ: 'Europe/Vienna' },
  },
});
