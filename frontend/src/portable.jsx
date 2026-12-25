/* oxlint-disable react/only-export-components -- standalone entry point, no hot reload */
import { createRoot } from 'react-dom/client';
import { HashRouter, Link, Navigate, Route, Routes, useParams, useLocation } from 'react-router-dom';
import { useEffect } from 'react';
import './index.css';
import { Home, Architecture, Overview } from './pages/Showcase';
import Demo from './pages/Workspace';
import Simulation from './pages/Simulation';
import { samples } from './sample';

function Invoice() {
  const {id} = useParams();
  const entry = samples.find(item => item.case_id === id);
  if (!entry) return <Navigate to="/cockpit" replace/>;
  return <main className="rg">
    <nav><Link to="/">← RevGuard</Link><Link to="/cockpit">Dashboard</Link></nav>
    <div className="rg-heading"><div><div className="rg-kicker">Sample invoice · {id}</div>
      <h1>₹{entry.amount / 100} renewal</h1></div>
      <Link className="rg-cta" to="/simulate">Run a simulation</Link></div>
    <section className="rg-story"><h2>{entry.status.replaceAll('_', ' ')}</h2>
      <p>{entry.diagnosis.explanation}</p>
      <h2>Decision</h2><p>{entry.policy.decision.replaceAll('_', ' ')}</p>
      <p>This example stays fixed when you run a new simulation.</p></section>
  </main>;
}

function Pages() {
  const {pathname} = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return <Routes>
    <Route path="/" element={<Home/>}/>
    <Route path="/demo" element={<Demo/>}/>
    <Route path="/simulate" element={<Simulation/>}/>
    <Route path="/cockpit" element={<Overview/>}/>
    <Route path="/docs" element={<Architecture/>}/>
    <Route path="/cases/:id" element={<Invoice/>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes>;
}
createRoot(document.getElementById('root')).render(<HashRouter><Pages/></HashRouter>);
