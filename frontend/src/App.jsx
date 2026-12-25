import { lazy, Suspense } from 'react';
import { Home, Overview, Architecture, SampleInvoice } from './pages/Showcase';
import { sampleMode } from './api';
import Simulation from './pages/Simulation';
import Demo from './pages/Workspace';
import Merchant from './pages/Merchant';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Layout } from './components/Layout';
const LandingPage = sampleMode ? Home : lazy(() => import('./pages/LandingPage'));
const Dashboard = sampleMode ? Overview : lazy(() => import('./pages/Dashboard'));
import Cases from './pages/Cases';
import CaseDetail from './pages/CaseDetail';
import ReviewQueue from './pages/ReviewQueue';
import Metrics from './pages/Metrics';
const Docs = sampleMode ? Architecture : lazy(() => import('./pages/Docs'));
import './index.css';

function Frame({children}) {
  return sampleMode ? children : <Layout>{children}</Layout>;
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<p>Loading…</p>}><Routes>
        {/* Standalone Full-Width Landing Page */}
        <Route path="/" element={<LandingPage />} />
        <Route path="/demo" element={<Demo />} />
        <Route path="/merchant" element={<Merchant />} />
        <Route path="/simulate" element={<Simulation />} />

        {/* Cockpit & Operational App wrapped in Layout */}
        <Route path="/cockpit" element={<Frame><Dashboard /></Frame>} />
        <Route path="/dashboard" element={<Frame><Dashboard /></Frame>} />
        <Route path="/cases" element={sampleMode ? <Overview/> : <Layout><Cases /></Layout>} />
        <Route path="/cases/:caseId" element={sampleMode ? <SampleInvoice/> : <Layout><CaseDetail /></Layout>} />
        <Route path="/review" element={sampleMode ? <Overview review/> : <Layout><ReviewQueue /></Layout>} />
        <Route path="/metrics" element={<Layout><Metrics /></Layout>} />
        <Route path="/docs" element={<Frame><Docs /></Frame>} />

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes></Suspense>
    </BrowserRouter>
  );
}
