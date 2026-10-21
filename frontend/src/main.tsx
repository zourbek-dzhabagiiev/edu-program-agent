import '@fontsource/golos-text/cyrillic-400.css';
import '@fontsource/golos-text/cyrillic-500.css';
import '@fontsource/golos-text/cyrillic-600.css';
import '@fontsource/golos-text/cyrillic-700.css';
import '@fontsource/golos-text/latin-400.css';
import '@fontsource/golos-text/latin-500.css';
import '@fontsource/golos-text/latin-600.css';
import '@fontsource/golos-text/latin-700.css';
import '@fontsource/inter/latin-500.css';
import '@fontsource/inter/cyrillic-500.css';
import './styles/shadcn.css';
import './styles/legacy.css';
import './styles/motion.css';
import { createRoot } from 'react-dom/client';
import { LazyMotion, domAnimation } from 'motion/react';
import { App } from './App';
import { Toaster } from '@/components/ui/sonner';

createRoot(document.getElementById('root')!).render(
  <LazyMotion features={domAnimation} strict>
    <App />
    <Toaster position="bottom-right" />
  </LazyMotion>,
);
