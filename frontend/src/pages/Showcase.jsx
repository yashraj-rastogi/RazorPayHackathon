import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ArrowUpRight, ShieldCheck, Repeat2, Check, Clock3, Ban, Layers, LockKeyhole, FileCheck2 } from 'lucide-react';
import { samples } from '../sample';
import './Showcase.css';

const repo = 'https://github.com/yashraj-rastogi/RevGaurd';
const money = paise => '₹' + (paise / 100).toLocaleString('en-IN');
const groups = [
  {status: 'QUEUED_FOR_REVIEW', label: 'In review', color: '#ffb443', icon: Clock3},
  {status: 'RECOVERED', label: 'Recovered', color: '#3da686', icon: Check},
  {status: 'CLOSED', label: 'Closed', color: '#a1b1c9', icon: Ban},
];

function Top({active}) {
  return <nav className="rg-nav" aria-label="Main">
    <Link to="/" className="rg-logo"><ShieldCheck size={31} strokeWidth={2.5}/>RevGuard</Link>
    <div>
      <Link aria-current={active === 'cases' ? 'page' : undefined} to="/cockpit">Dashboard</Link>
      <Link aria-current={active === 'docs' ? 'page' : undefined} to="/docs">Architecture</Link>
      {import.meta.env.VITE_FIREBASE_API_KEY && <Link to="/merchant">Merchant sign in</Link>}
      <a href={repo}>GitHub <ArrowUpRight size={16}/></a>
    </div>
  </nav>;
}

function Ticket() {
  const [count, setCount] = useState(1);
  return <section className="rg-board" aria-label="Duplicate event illustration">
    <div className="rg-ticket">
      <div className="rg-line"><span>RENEWAL / 0799</span><span className="rg-dot">In review</span></div>
      <strong>₹799<span>.00</span></strong>
      <p>Monthly subscription</p>
      <div className="rg-cut"/>
      <div className="rg-tally" aria-live="polite">
        <div><b>{count}</b>Events</div><div><b>1</b>Invoice</div><div><b>1</b>Case</div>
      </div>
      <button onClick={() => setCount(n => n + 1)}><Repeat2 size={19}/>Replay event</button>
    </div>
    <div className="rg-caption" aria-live="polite">{count > 1 ? 'Duplicate ignored. Still one case.' : 'Sample data · Replay to test deduplication'}</div>
  </section>;
}

export function Home() {
  return <main className="rg">
    <Top/>
    <div className="rg-hero">
      <section>
        <div className="rg-kicker">Subscription recovery</div>
        <h1>One renewal.<br/>One <em>recovery.</em></h1>
        <p>When a recurring payment fails, RevGuard checks for bank retries, respects customer opt-outs and counts a recovery only after the invoice is settled.</p>
        <div className="rg-links">
          <Link className="rg-cta" to="/simulate">Try the ₹799 demo <ArrowRight size={20}/></Link>
          <Link to="/demo">Explore merchant dashboard <ArrowUpRight size={17}/></Link>
          <Link to="/cases/demo-799">Inspect sample case</Link>
        </div>
        <small>No sign-in, real charges or customer messages.</small>
      </section>
      <Ticket/>
    </div>
    <section className="rg-strip">
      <div><Layers/><h2>One case per invoice</h2><p>Repeated events share one case, even if their delivery IDs differ.</p></div>
      <div><LockKeyhole/><h2>Consent before contact</h2><p>Try a STOP reply. It blocks further reminders without waiting for an AI decision.</p></div>
      <div><FileCheck2/><h2>Proof before credit</h2><p>Compare a bank retry with a payment after a reminder. Check what happens when amounts differ.</p></div>
    </section>
    <footer>Built by Yashraj Rastogi <Link to="/docs">Explore the engineering <ArrowRight size={16}/></Link></footer>
  </main>;
}

export function Overview() {
  const [filter, setFilter] = useState('');
  const sum = rows => rows.reduce((total, row) => total + row.amount, 0);
  const total = sum(samples);
  const metrics = groups.map(group => {
    const rows = samples.filter(row => row.status === group.status);
    return {...group, amount: sum(rows), rows};
  });
  const visible = samples.filter(item => !filter || item.status === filter);
  return <main className="rg"><Top active="cases"/>
    <div className="rg-heading">
      <div><div className="rg-kicker">Read-only demo</div><h1>Sample renewal outcomes</h1></div>
      <Link className="rg-cta" to="/simulate">Run a simulation <ArrowRight size={18}/></Link>
    </div>
    <section className="rg-summary">
      <div><small>Invoice value across {samples.length} sample cases</small><strong>{money(total)}</strong></div>
      <div className="rg-bar" aria-hidden="true">{metrics.map(m =>
        <span key={m.status} style={{background:m.color, width: (100*m.amount/total)+'%'}}/>)}</div>
      <div className="rg-key">{metrics.map(m => <div key={m.status}><i style={{background:m.color}}/>{m.label} <b>{money(m.amount)}</b></div>)}</div>
    </section>
    <div className="rg-filters" aria-label="Filter cases">
      {[{status:'',label:'All',rows:samples}, ...metrics].map(m =>
        <button key={m.status} aria-pressed={filter===m.status} onClick={() => setFilter(m.status)}>{m.label} ({m.rows.length})</button>)}
    </div>
    <section aria-live="polite"><p>{visible.length} {visible.length === 1 ? 'invoice' : 'invoices'} · {money(sum(visible))}</p>
      {visible.map(item => {
        const {label, icon: Icon, color} = groups.find(m => m.status === item.status);
        return <Link key={item.case_id} to={'/cases/'+item.case_id} className="rg-row">
          <span style={{background:color}}><Icon size={20}/></span><div><b>{item.case_id} · {label}</b><p>{item.diagnosis.explanation}</p></div>
          <strong>{money(item.amount)}</strong><ArrowRight size={20}/>
        </Link>;
      })}
    </section>
    <footer>Fixed examples. Running a simulation leaves these totals unchanged.</footer>
  </main>;
}

export function Architecture() {
  return <main className="rg"><Top active="docs"/>
    <div className="rg-heading"><div><div className="rg-kicker">Read-only demo</div><h1>System Architecture</h1></div>
      <Link to="/simulate" className="rg-cta">Try the demo <ArrowRight size={18}/></Link></div>
    <div className="rg-story">
      <h2>What runs where</h2>
      <p>The React simulator runs entirely in the browser. The staging workspace uses Firebase authentication, a FastAPI service and Firestore. Each merchant request checks the user’s membership and role before selecting a workspace.</p>
      <h2>What happens when two workers race?</h2>
      <p>One Firestore transaction reserves the event, invoice, action and job. A duplicate reads the existing result. Workers claim jobs with a conditional write that checks the last update time. An expired worker cannot finish a replacement worker’s job.</p>
      <h2>What the benchmark measured</h2>
      <p>Eight concurrent clients submitted 100 distinct synthetic invoices and replayed all 100. The local Firestore emulator recorded 100 distinct actions with zero request errors. The 95th percentile was 87.21 ms for new invoices and 63.90 ms for replays. This measures the transaction layer only.</p>
      <h2>What still needs external verification</h2>
      <p>Razorpay Payments accepted the test credentials. Subscriptions returned HTTP 401. External subscription callbacks, WhatsApp delivery and hosted background workers remain unverified. The public demo uses no provider credentials.</p>
      <div className="rg-links"><Link to="/cockpit">Browse sample cases <ArrowRight size={18}/></Link><a href={repo}>View repository <ArrowUpRight size={17}/></a></div>
    </div>
  </main>;
}
