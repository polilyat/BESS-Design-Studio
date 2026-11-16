import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import 'dockview-react/dist/styles/dockview.css';
import '@xyflow/react/dist/style.css';
import './styles.css';
import { App } from './app/App';

// Prevent WebView2 from navigating to a file dropped outside the Chat composer.
for (const type of ['dragover', 'drop'] as const) window.addEventListener(type, (event) => {
  if (event.dataTransfer?.types.includes('Files')) event.preventDefault();
});

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
