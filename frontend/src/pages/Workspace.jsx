import {money} from "./recoveryPolicy";
import {useEffect,useState} from 'react';
import {Link,useLocation} from 'react-router-dom';
import {ShieldCheck, LayoutDashboard, Layers, PlayCircle, BookOpen} from 'lucide-react';
import RecoveryReport, {Recommendation} from './RecoveryReport';
import './Merchant.css';

export function Workspace({children, demo=false, invoice}) {
  const {hash}=useLocation();
  useEffect(()=>{
    if (hash === '#queue' || hash === '#overview') document.getElementById(hash.slice(1))?.scrollIntoView();
  },[hash]);
  return <div className="rg-work">
    <nav aria-label="Workspace">
      <Link to="/" className="work-logo"><ShieldCheck/>RevGuard</Link>
      <Link aria-current={!invoice && hash!=="#queue"?"location":undefined} to={invoice?"/cockpit":"#overview"}><LayoutDashboard/>{invoice?"Dashboard":"Overview"}</Link>
      <Link aria-current={invoice || hash==="#queue"?"location":undefined} to={invoice?"/cases":"#queue"}><Layers/>Cases</Link>
      <Link to="/simulate"><PlayCircle/>Simulator</Link>
      <Link to="/docs"><BookOpen/>Architecture</Link>
    </nav>
    <main className="merchant" id="overview">
      <small className="work-mode">{invoice ? 'Read-only demo · Sample data' : demo ? 'Interactive demo · Fictional data' : 'Staging · Test data only'}</small>
      <h1>{invoice ? 'Sample invoice · '+invoice : 'Merchant workspace'}</h1>
      {children}
    </main>
  </div>;
}

const labels = {REVIEW:'Needs review', RETRY_PENDING:'Awaiting retry', PROVIDER_PAID:'Paid'};
const rank = item => item.source === 'synthetic' ? 4 :
  ({REVIEW:0, RETRY_PENDING:1, PROVIDER_PAID:2}[item.status] ?? 3);

export function CaseInspector({id,amount,status,tone,version,children}) {
  return <article className="case-inspector">
    <header>
      <div><small>Case reference · {version}</small><strong>{id}</strong></div>
      <span className={'work-chip tone-'+tone}>{status}</span>
      <strong>{money(amount)}</strong>
    </header>
    {children}
  </article>;
}

export function Queue({items, children, more,canPreview=false,initial=""}) {
  const [expanded,expand]=useState(initial);
  const [search, find] = useState('');
  const [filter, select] = useState('');
  const [sort, order] = useState('priority');
  const rows = items.filter(item => item.id.toLowerCase().includes(search.trim().toLowerCase())
    && (!filter || (item.source === 'synthetic' ? 'simulation' : item.status) === filter))
    .sort((a,b) => (sort === 'priority' && rank(a)-rank(b)) || b.amountPaise-a.amountPaise);
  return <section id="queue">
    <h2>Recovery cases</h2>
    <div className="work-filter">
      <input type="search" aria-label="Search case ID" placeholder="Search case ID" value={search} onChange={e=>find(e.target.value)}/>
      <select aria-label="Case status" value={filter} onChange={e=>select(e.target.value)}>
        <option value="">All cases</option>
        {Object.entries(labels).map(([id,name])=><option key={id} value={id}>{name}</option>)}
        <option value="simulation">Simulations</option>
      </select>
      <select aria-label="Sort cases" value={sort} onChange={e=>order(e.target.value)}>
        <option value="priority">Review first</option><option value="amount">Highest value</option>
      </select>
    </div>
    <small aria-live="polite">{rows.length} of {items.length} loaded cases{more && ' · Load more to extend search'}</small>
    {!rows.length && <p>{items.length ? 'No matching cases.' : 'No cases in this workspace yet.'}</p>}
    {!!rows.length && <table className="case-grid">
      <thead><tr><th>Case</th><th>Status</th><th>Invoice</th><th>Details</th></tr></thead>
      {rows.map(item=><tbody key={item.id}>
        <tr><td>{item.id.length>21 ? item.id.slice(0,5)+'…'+item.id.slice(-9) : item.id}</td>
          <td><span className={'work-chip tone-'+rank(item)}>{item.source==='synthetic'?'Simulation':labels[item.status]||'Unknown'}</span></td>
          <td>{money(item.amountPaise)}</td>
          <td><button className="btn" aria-expanded={expanded===item.id} aria-label={(expanded===item.id?'Close ':'Inspect ')+item.id}
            onClick={()=>expand(expanded===item.id?'':item.id)}>{expanded===item.id?'Close':'Inspect'}</button></td>
        </tr>
        {expanded===item.id && <tr><td colSpan="4"><CaseInspector id={item.id} amount={item.amountPaise} tone={rank(item)}
          status={item.source==='synthetic'?'Simulation':labels[item.status]||'Unknown'} version={'Version '+item.version}>
          <Recommendation key={item.version} item={item} canPreview={canPreview}/>
          {children(item)}
        </CaseInspector></td></tr>}
      </tbody>)}
    </table>}
  </section>;
}

const sample = [
  ['INV-1042','REVIEW',249900], ['INV-1039','RETRY_PENDING',79900],
  ['INV-1038','PROVIDER_PAID',149900], ['INV-1035','RETRY_PENDING',49900],
].map(([id,status,amountPaise])=>({id,status,amountPaise,version:1,source:'razorpay_test'}));

export default function Demo() {
  const [selected, show] = useState('');
  const [paid, settle] = useState(false);
  const items = sample.map(row=>paid && row.id==='INV-1042' ? {...row,status:'PROVIDER_PAID',version:2} : row);
  function group(status) {
    const rows = items.filter(row=>row.status===status);
    return {quantity:rows.length, paise:rows.reduce((sum,row)=>sum+row.amountPaise,0)};
  }
  return <Workspace demo>
    <p>Inspect a case to try a reminder preview, or simulate a settlement.</p>
    <button className="btn btn-primary" onClick={()=>{settle(!paid);show(paid?'':'INV-1042');}}>
      {paid?'Reset demo':'Simulate settlement for INV-1042'}
    </button>
    <p role="status">{paid && 'INV-1042 settled in the demo. Outstanding balance reduced by ₹2,499.'}</p>
    <RecoveryReport data={{cases:items.length,synthetic:0,unmatched:0,review:group('REVIEW'),
      pending:group('RETRY_PENDING'),providerPaise:group('PROVIDER_PAID').paise,reminderPaise:0}} demo/>
    <Queue key={String(paid)} items={items} initial={paid?"INV-1042":""} canPreview>{item=><>
      <button className="btn" aria-expanded={selected===item.id} onClick={()=>show(selected===item.id?'':item.id)}>View history</button>
      {selected===item.id && <ol className="work-log">
        <li>09:00 · Renewal invoice issued</li>
        <li>09:05 · Initial charge failed</li>
        <li>09:10 · {item.id==='INV-1042'?'Mandate flagged for review':'Retry scheduled'}</li>
        {item.status==='PROVIDER_PAID' && <li>10:30 · Settlement recorded</li>}
      </ol>}
    </>}</Queue>
  </Workspace>;
}
