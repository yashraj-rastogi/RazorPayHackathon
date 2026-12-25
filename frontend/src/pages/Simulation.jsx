import { useReducer, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowRight, RotateCcw, CheckCircle2 } from 'lucide-react';
import { start, steps, move } from '../rehearsal';
import './Simulation.css';

const alternatives = {
  pending: ['bank', 'Bank retry succeeds'], review: ['decline', 'Decline reminder'],
  accepted: ['fail', 'Delivery fails'], receipt: ['mismatch', 'Amount differs'],
};

export default function Simulation() {
  const [state, dispatch] = useReducer(move, null, start);
  const [replayed, setReplayed] = useState(false);
  const {phase, paidBy, history, messages} = state;
  const [title, summary, action, label] = steps[phase];
  const alternate = alternatives[phase];
  function reset() { dispatch('reset'); setReplayed(false); }
  return <main className="sim">
    <nav><Link to="/"><ArrowLeft size={17}/> RevGuard</Link>
      <button onClick={reset}><RotateCcw size={15}/> Reset demo</button></nav>
    <header><span>INTERACTIVE DEMO</span><h1>Recover a ₹799 renewal</h1>
      <p>Sample data only. No real payments, messages or provider requests.</p></header>
    <dl>{[['Outstanding', paidBy ? '₹0' : '₹799'], ['Bank retry', paidBy === 'bank' ? '₹799' : '₹0'],
      ['After reminder', paidBy === 'reminder' ? '₹799' : '₹0'], ['Reminders', messages]].map(([name, value]) =>
      <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    <div className="sim-grid">
      <section>
        <div className="sim-meta">INVOICE / INV-0799</div>
        <div aria-live="polite" aria-atomic="true">
          <h2>{paidBy && <CheckCircle2 size={24}/>} {title}</h2>
          <p>{paidBy === 'bank' ? 'The bank collected ₹799. No reminder was needed or credited.' : summary}</p>
          {replayed && <p className="sim-note">Duplicate ignored. The totals are unchanged.</p>}
        </div>
        {['review','accepted','delivered'].includes(phase) && <blockquote>
          <strong>{phase === 'review' ? 'Reminder draft' : 'Simulated reminder'}</strong>
          Your ₹799 renewal didn’t go through. You can review the invoice in your account. Reply STOP to opt out.
        </blockquote>}
        <div className="sim-actions">
          {action && <button className="primary" onClick={() => dispatch(action)}>{label}<ArrowRight size={17}/></button>}
          {alternate && <button onClick={() => dispatch(alternate[0])}>{alternate[1]}</button>}
          {['review','accepted','delivered'].includes(phase) && <button onClick={() => dispatch('stop')}>Customer replies STOP</button>}
          {paidBy && <button onClick={() => {dispatch('match'); setReplayed(true);}}>Replay paid callback</button>}
          {!action && <button className="primary" onClick={reset}>Try another outcome</button>}
        </div>
      </section>
      <aside><h2>Event history</h2><ol>{history.map((event, i) =>
        <li key={event}><b>{String(i+1).padStart(2, '0')}</b>{event}</li>)}</ol>
        <Link to="/cockpit">Explore the sample dashboard <ArrowRight size={16}/></Link>
      </aside>
    </div>
  </main>;
}
