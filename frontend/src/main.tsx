import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource/figtree/400.css';
import '@fontsource/figtree/500.css';
import '@fontsource/figtree/600.css';
import '@fontsource/figtree/700.css';
import './styles.css';
import { App } from './App';
import { DashboardDataProvider } from './data/DashboardDataProvider';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DashboardDataProvider>
      <App />
    </DashboardDataProvider>
  </StrictMode>,
);
