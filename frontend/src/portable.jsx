/* oxlint-disable react/only-export-components -- standalone entry point, no hot reload */
import { createRoot } from 'react-dom/client';
import { HashRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useEffect } from 'react';
import './index.css';
import { Home, Architecture, Overview, SampleInvoice } from './pages/Showcase';
import Demo from './pages/Workspace';
import Simulation from './pages/Simulation';

function Pages() {
  const {pathname} = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return <Routes>
    <Route path="/" element={<Home/>}/>
    <Route path="/demo" element={<Demo/>}/>
    <Route path="/simulate" element={<Simulation/>}/>
    <Route path="/cockpit" element={<Overview/>}/>
    <Route path="/docs" element={<Architecture/>}/>
    <Route path="/cases/:caseId" element={<SampleInvoice/>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes>;
}
createRoot(document.getElementById('root')).render(<HashRouter><Pages/></HashRouter>);
