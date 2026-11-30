import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  UploadCloud,
  Download,
  Search,
  GraduationCap,
  BriefcaseBusiness,
  Wifi,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Database,
  RefreshCw,
  Clock,
} from 'lucide-react';
import { useMsal } from '@azure/msal-react';

const BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

const categoryDefs = [
  { key: 'education', name: 'Education', icon: GraduationCap },
  { key: 'business', name: 'Business', icon: BriefcaseBusiness },
  { key: 'broadband', name: 'Broadband', icon: Wifi },
];

const socialPlatforms = [
  { key: 'Facebook', label: 'Facebook', color: '#1877F2' },
  { key: 'Instagram', label: 'Instagram', color: '#E1306C' },
  { key: 'LinkedIn', label: 'LinkedIn', color: '#0A66C2' },
];

const priorityColors = {
  High: { bg: '#dcfce7', color: '#166534', border: '#86efac' },
  Moderate: { bg: '#fef9c3', color: '#854d0e', border: '#fde047' },
  Low: { bg: '#fee2e2', color: '#991b1b', border: '#fca5a5' },
};

const crmStatusColors = {
  'Created in CRM': { bg: '#dcfce7', color: '#166534' },
  'Not Created — Unqualified': { bg: '#fee2e2', color: '#991b1b' },
  'Not Created — RTOM Unmapped': { bg: '#fef3c7', color: '#92400e' },
  'Not Created — Missing Mandatory Fields': { bg: '#fef3c7', color: '#92400e' },
  'CRM Creation Failed': { bg: '#fee2e2', color: '#991b1b' },
  'Skipped — Duplicate': { bg: '#e0e7ff', color: '#3730a3' },
};

export function SLTMobitelLogo() {
  return (
    <svg
      viewBox="0 0 215 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      style={{ height: '42px', width: 'auto', display: 'block', flexShrink: 0 }}
      aria-label="SLTMOBITEL"
    >
      <rect x="18" y="4" width="5.2" height="19" rx="2.6" transform="rotate(28 18 4)" fill="#004C97" />
      <rect x="29" y="6" width="5.2" height="21" rx="2.6" transform="rotate(28 29 6)" fill="#00AEEF" />
      <rect x="23" y="17" width="5.2" height="19" rx="2.6" transform="rotate(28 23 17)" fill="#58B947" />
      <rect x="34" y="19" width="5.2" height="12" rx="2.6" transform="rotate(28 34 19)" fill="#003B73" />
      <text x="34" y="53" fontFamily="'Inter', 'Segoe UI', Arial, sans-serif" fontWeight="800" fontSize="24" letterSpacing="0.5">
        <tspan fill="#004C97">SLT</tspan>
        <tspan fill="#58B947">MOBITEL</tspan>
      </text>
    </svg>
  );
}

function PriorityBadge({ priority, score }) {
  if (!priority && score == null) return <span className="subtle">—</span>;
  const style = priorityColors[priority] || { bg: '#f1f5f9', color: '#475569', border: '#cbd5e1' };
  const hasScore = score !== null && score !== undefined && score !== '';
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        padding: '2px 10px',
        borderRadius: '12px',
        fontSize: '0.78rem',
        fontWeight: 600,
        background: style.bg,
        color: style.color,
        border: `1px solid ${style.border}`,
        whiteSpace: 'nowrap',
      }}
    >
      <span>{priority || 'Scored'}</span>
      {hasScore && (
        <span style={{ opacity: 0.85, fontWeight: 700 }}>
          ({score})
        </span>
      )}
    </span>
  );
}

function CRMStatusBadge({ status }) {
  if (!status) return <span className="subtle">—</span>;
  const style = crmStatusColors[status] || { bg: '#f1f5f9', color: '#475569' };
  return (
    <span
      style={{
        display: 'inline-block',
        padding: '3px 10px',
        borderRadius: '8px',
        fontSize: '0.75rem',
        fontWeight: 500,
        background: style.bg,
        color: style.color,
        whiteSpace: 'nowrap',
      }}
    >
      {status}
    </span>
  );
}

export default function App() {
  const { accounts } = useMsal();
  const account = accounts[0];
  const userName = account?.name || '';
  const userEmail = account?.username || '';
  const initial = (userName || userEmail || '?').trim().charAt(0).toUpperCase();

  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const accountMenuRef = useRef(null);

  // SQLite Social Media Platform Tabs State
  const [activeSocialPlatform, setActiveSocialPlatform] = useState('Facebook');
  const [socialLeads, setSocialLeads] = useState([]);
  const [socialCounts, setSocialCounts] = useState({
    Facebook: 0,
    Instagram: 0,
    LinkedIn: 0,
    total: 0,
  });
  const [loadingSocial, setLoadingSocial] = useState(false);
  const [socialSearch, setSocialSearch] = useState('');
  const [socialStatusFilter, setSocialStatusFilter] = useState('all');

  // Weekly Excel Workbook Upload State
  const [category, setCategory] = useState('education');
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [showOriginal, setShowOriginal] = useState(false);
  const [sheet, setSheet] = useState('all');

  // Close the account menu when clicking anywhere outside it
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(e.target)) {
        setAccountMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Local logout only: clears this app's login and shows the login popup again
  const handleLogout = () => {
    sessionStorage.clear();
    window.location.reload();
  };

  const fetchSocialLeadsFromDb = useCallback(async (platform, silent = false) => {
    if (!silent) setLoadingSocial(true);
    try {
      const res = await fetch(`${BASE}/api/webhook/leads?source=${encodeURIComponent(platform)}`);
      if (res.ok) {
        const data = await res.json();
        setSocialLeads(Array.isArray(data.leads) ? data.leads : []);
        if (data.counts) {
          setSocialCounts(data.counts);
        }
      }
    } catch {
      // Ignore silent background sync errors
    } finally {
      if (!silent) setLoadingSocial(false);
    }
  }, []);

  useEffect(() => {
    fetchSocialLeadsFromDb(activeSocialPlatform, false);
    const timer = setInterval(() => {
      fetchSocialLeadsFromDb(activeSocialPlatform, true);
    }, 6000);
    return () => clearInterval(timer);
  }, [activeSocialPlatform, fetchSocialLeadsFromDb]);

  const handleSelectSocialPlatform = (platform) => {
    setActiveSocialPlatform(platform);
    setSocialSearch('');
    setSocialStatusFilter('all');
  };

  const filteredSocialLeads = socialLeads.filter((item) => {
    const matchesStatus =
      socialStatusFilter === 'all' ||
      (socialStatusFilter === 'qualified' && Boolean(item.qualified)) ||
      (socialStatusFilter === 'unqualified' && !item.qualified);

    const hay = [
      item.name,
      item.phone,
      item.email,
      item.city,
      item.category,
      item.feedback,
      item.reason,
      item.crm_status,
      item.rtom_area,
      item.received_at,
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return matchesStatus && hay.includes(socialSearch.toLowerCase());
  });

  const resetExcel = () => {
    setFile(null);
    setResult(null);
    setError('');
    setQuery('');
    setSheet('all');
  };

  async function analyze(e) {
    e.preventDefault();
    if (!file) return setError('Please choose an Excel (.xlsx) file.');
    setBusy(true);
    setError('');
    setResult(null);
    setSheet('all');

    const body = new FormData();
    body.append('category', category);
    body.append('file', file);

    try {
      const r = await fetch(`${BASE}/api/analyze`, { method: 'POST', body });
      const json = await r.json();
      if (!r.ok) throw new Error(json.detail || 'Analysis failed');
      setResult(json);
    } catch (e) {
      setError(e.message + ' — make sure FastAPI is running.');
    } finally {
      setBusy(false);
    }
  }

  function download() {
    if (result) window.location.href = `${BASE}/api/export/${result.analysis_id}`;
  }

  const excelRows = (result?.rows || []).map((r, idx) => ({
    ...r,
    id: r.id || `excel-${r.sheet || 'sheet'}-${r.row ?? idx}-${idx}`,
    feedback:
      [
        r.original?.['Customer Feedback'],
        r.original?.['Feedback'],
        r.original?.['Column G'],
        r.original?.['Column H'],
        r.original?.['Column I'],
        r.original?.['2nd Call Remarks'],
      ]
        .filter(Boolean)
        .join(' | ') || '—',
  }));

  const sheets = [...new Set(excelRows.map((x) => x.sheet).filter(Boolean))];
  const shownExcel = excelRows.filter((row) => {
    const sheetMatches = sheet === 'all' || row.sheet === sheet;
    const searchTarget = [
      row.name,
      row.phone,
      row.reason,
      row.feedback,
      row.sheet,
      row.priority,
      row.crm_status,
      row.rtom_area,
      ...Object.values(row.original || {}),
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return sheetMatches && searchTarget.includes(query.toLowerCase());
  });
  const columns = [...new Set(shownExcel.flatMap((x) => Object.keys(x.original || {})))];

  return (
    <div className="page">
      <header className="topbar">
        <SLTMobitelLogo />
        <div>
          <strong>Lead Qualification</strong>
          <div className="subtle">Social Media-to-CRM Lead Integration · AI Enablement Platform</div>
        </div>
        <span className="topright">SQLITE DB · CRM INTEGRATION</span>

        {account && (
          <div
            ref={accountMenuRef}
            style={{ position: 'relative', flexShrink: 0, marginLeft: '12px' }}
          >
            <button
              type="button"
              onClick={() => setAccountMenuOpen((o) => !o)}
              aria-label="Account menu"
              style={{
                width: '40px',
                height: '40px',
                borderRadius: '50%',
                border: 'none',
                background: '#58B947',
                color: '#ffffff',
                fontWeight: 600,
                fontSize: '0.95rem',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
              }}
            >
              {initial}
            </button>

            {accountMenuOpen && (
              <div
                style={{
                  position: 'absolute',
                  right: 0,
                  top: '48px',
                  minWidth: '240px',
                  background: '#ffffff',
                  border: '1px solid #e2e8f0',
                  borderRadius: '12px',
                  boxShadow: '0 10px 25px rgba(0, 0, 0, 0.15)',
                  overflow: 'hidden',
                  zIndex: 1000,
                }}
              >
                <div
                  style={{
                    padding: '12px 16px',
                    borderBottom: '1px solid #f1f5f9',
                  }}
                >
                  {userName && (
                    <div
                      style={{
                        fontSize: '0.9rem',
                        fontWeight: 600,
                        color: '#0f172a',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {userName}
                    </div>
                  )}
                  <div
                    style={{
                      fontSize: '0.78rem',
                      color: '#64748b',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {userEmail}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  onMouseEnter={(e) => (e.currentTarget.style.background = '#fef2f2')}
                  onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
                  style={{
                    width: '100%',
                    textAlign: 'left',
                    padding: '10px 16px',
                    border: 'none',
                    background: 'transparent',
                    color: '#dc2626',
                    fontSize: '0.9rem',
                    fontWeight: 500,
                    cursor: 'pointer',
                  }}
                >
                  Logout
                </button>
              </div>
            )}
          </div>
        )}
      </header>

      <main className="content">
        <div className="intro">
          <div>
            <div className="eyebrow">CAMPAIGN INTELLIGENCE</div>
            <h1>Qualify, map and create CRM leads.</h1>
            <p>
              Incoming Facebook, Instagram, and LinkedIn leads are stored permanently in the SQL
              database with arrival timestamps, qualified automatically, mapped to RTOM areas,
              and routed to CRM or Brand Marketing.
            </p>
          </div>
          <div className="introicon">
            <ShieldCheck size={32} />
          </div>
        </div>

        {/* ── Social Media SQL Database Section (Facebook / Instagram / LinkedIn Buttons) ── */}
        <section className="panel" style={{ marginBottom: '20px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
              marginBottom: '14px',
            }}
          >
            <div>
              <div
                className="sectiontitle"
                style={{ display: 'flex', alignItems: 'center', gap: '8px' }}
              >
                <Database size={18} /> Social Media Incoming Leads (SQL Database)
              </div>
              <p className="subtle" style={{ margin: '2px 0 0' }}>
                Click Facebook, Instagram, or LinkedIn below to open stored leads with arrival timestamps.
              </p>
            </div>
            <button
              type="button"
              onClick={() => fetchSocialLeadsFromDb(activeSocialPlatform, false)}
              disabled={loadingSocial}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '6px',
                padding: '8px 14px',
                borderRadius: '10px',
                border: '1px solid #cbd5e1',
                background: '#ffffff',
                color: '#0f172a',
                fontWeight: 500,
                cursor: 'pointer',
              }}
            >
              <RefreshCw size={15} />
              <span>{loadingSocial ? 'Loading…' : 'Refresh DB'}</span>
            </button>
          </div>

          {/* Platform Buttons: Facebook | Instagram | LinkedIn */}
          <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginBottom: '16px' }}>
            {socialPlatforms.map((p) => {
              const isSelected = activeSocialPlatform === p.key;
              const count = socialCounts[p.key] ?? 0;
              return (
                <button
                  key={p.key}
                  type="button"
                  onClick={() => handleSelectSocialPlatform(p.key)}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '10px',
                    padding: '12px 20px',
                    borderRadius: '12px',
                    border: isSelected ? `2px solid ${p.color}` : '1px solid #cbd5e1',
                    background: isSelected ? `${p.color}12` : '#ffffff',
                    color: '#0f172a',
                    fontWeight: 700,
                    fontSize: '0.95rem',
                    cursor: 'pointer',
                  }}
                >
                  <span
                    style={{
                      width: '10px',
                      height: '10px',
                      borderRadius: '50%',
                      background: p.color,
                    }}
                  />
                  <span>{p.label}</span>
                  <span
                    style={{
                      padding: '2px 9px',
                      borderRadius: '999px',
                      fontSize: '0.8rem',
                      background: isSelected ? p.color : '#e2e8f0',
                      color: isSelected ? '#ffffff' : '#334155',
                    }}
                  >
                    {count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Search & Status Filter inside Active Platform */}
          <div className="filters" style={{ marginBottom: '12px' }}>
            <input
              aria-label="Search social leads"
              value={socialSearch}
              onChange={(e) => setSocialSearch(e.target.value)}
              placeholder={`Search ${activeSocialPlatform} leads by name, phone, city, time, CRM status…`}
            />
            <select
              aria-label="Filter qualification"
              value={socialStatusFilter}
              onChange={(e) => setSocialStatusFilter(e.target.value)}
            >
              <option value="all">
                All {activeSocialPlatform} leads ({socialLeads.length})
              </option>
              <option value="qualified">Qualified only</option>
              <option value="unqualified">Unqualified only</option>
            </select>
          </div>

          {/* SQL Table for Selected Platform */}
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Received Time</th>
                  <th>Name</th>
                  <th>Phone</th>
                  <th>City</th>
                  <th>Category</th>
                  <th>Priority</th>
                  <th>Customer Feedback</th>
                  <th>Qualification Reason</th>
                  <th>CRM Status</th>
                  <th>RTOM Area</th>
                </tr>
              </thead>
              <tbody>
                {filteredSocialLeads.map((r) => (
                  <tr key={r.id || r.db_id}>
                    <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px' }}>
                        <Clock size={13} /> {r.received_at || '—'}
                      </span>
                    </td>
                    <td>{r.name || '—'}</td>
                    <td className="mono">{r.phone || '—'}</td>
                    <td>{r.city || '—'}</td>
                    <td style={{ textTransform: 'capitalize' }}>{r.category || '—'}</td>
                    <td>
                      <PriorityBadge priority={r.priority} score={r.score ?? r.priority_score} />
                    </td>
                    <td>{r.feedback || '—'}</td>
                    <td className="reason">{r.reason || '—'}</td>
                    <td>
                      <CRMStatusBadge status={r.crm_status} />
                    </td>
                    <td>{r.rtom_area || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filteredSocialLeads.length === 0 && (
              <div className="empty">
                No leads stored yet for <strong>{activeSocialPlatform}</strong>. Incoming leads
                from {activeSocialPlatform} will be saved automatically with their arrival
                timestamp.
              </div>
            )}
          </div>
        </section>

        {/* ── Weekly Excel Upload Section ── */}
        <form onSubmit={analyze} className="panel">
          <div className="sectiontitle">Select campaign category (Excel Workbook)</div>
          <div className="categorygrid">
            {categoryDefs.map((d) => {
              const I = d.icon;
              return (
                <button
                  type="button"
                  key={d.key}
                  className={'category ' + (category === d.key ? 'active' : '')}
                  onClick={() => {
                    setCategory(d.key);
                    resetExcel();
                  }}
                >
                  <I size={22} />
                  <strong>{d.name}</strong>
                </button>
              );
            })}
          </div>

          <div className="sectiontitle mt">Upload weekly Excel workbook</div>
          <label className="dropzone">
            <UploadCloud size={30} />
            <span className="filetitle">
              {file ? file.name : 'Choose .xlsx file to analyze'}
            </span>
            <small>Excel file up to 15 MB • All source worksheets supported</small>
            <input
              type="file"
              accept=".xlsx"
              onChange={(e) => {
                setFile(e.target.files?.[0] || null);
                setResult(null);
                setError('');
              }}
            />
          </label>

          <div className="actionbar">
            <span className="subtle">
              Only qualified leads will appear in the downloadable file.
            </span>
            <button type="submit" disabled={busy || !file} className="primary">
              <Search size={17} />
              {busy ? 'Analyzing…' : 'Find Top Leads'}
            </button>
          </div>

          {error && (
            <div role="alert" className="alert">
              <AlertTriangle size={17} />
              {error}
            </div>
          )}
        </form>

        {result && (
          <section className="panel results">
            <div className="resulthead">
              <div>
                <div className="sectiontitle">Excel Top Lead Results</div>
                <p className="subtle">
                  Qualified leads from uploaded workbook with RTOM mapping and CRM status.
                </p>
              </div>
              <button className="download" onClick={download}>
                <Download size={18} /> Download Excel
              </button>
            </div>

            <div className="metrics">
              <div>
                <small>Rows analyzed</small>
                <strong>{result.total_rows ?? 0}</strong>
              </div>
              <div>
                <small>Unique leads</small>
                <strong>{result.unique_rows ?? 0}</strong>
              </div>
              <div className="topmetric">
                <small>Top leads selected</small>
                <strong>{result.top_leads ?? 0}</strong>
              </div>
              <div>
                <small>Not selected</small>
                <strong>{result.excluded_rows ?? 0}</strong>
              </div>
            </div>

            {!!result?.warnings?.length && (
              <div className="warning">
                {result.warnings.map((w, i) => (
                  <div key={i}>⚠ {w}</div>
                ))}
              </div>
            )}

            <div className="filters">
              <input
                aria-label="Search results"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search customer, phone, priority, CRM status, RTOM…"
              />
              <select
                aria-label="Filter worksheet"
                value={sheet}
                onChange={(e) => setSheet(e.target.value)}
              >
                <option value="all">All worksheets</option>
                {sheets.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={showOriginal}
                  onChange={(e) => setShowOriginal(e.target.checked)}
                />
                Show all original columns
              </label>
            </div>

            <div className="tablewrap">
              <table>
                <thead>
                  <tr>
                    {showOriginal ? (
                      <>
                        {columns.map((c) => (
                          <th key={c}>{c}</th>
                        ))}
                        <th>Priority</th>
                        <th>Why Top Lead?</th>
                        <th>CRM Status</th>
                      </>
                    ) : (
                      <>
                        <th>Sheet</th>
                        <th>Name</th>
                        <th>Phone</th>
                        <th>Priority</th>
                        <th>Original feedback</th>
                        <th>Why Top Lead?</th>
                        <th>CRM Status</th>
                        <th>RTOM Area</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {shownExcel.map((r, i) => (
                    <tr key={r.id || `${r.sheet}-${r.row}-${i}`}>
                      {showOriginal ? (
                        <>
                          {columns.map((c) => (
                            <td key={c}>{r.original?.[c] || '—'}</td>
                          ))}
                          <td>
                            <PriorityBadge priority={r.priority} score={r.score ?? r.priority_score} />
                          </td>
                          <td className="reason">{r.reason}</td>
                          <td>
                            <CRMStatusBadge status={r.crm_status} />
                          </td>
                        </>
                      ) : (
                        <>
                          <td>
                            <span className="pill">{r.sheet}</span>
                          </td>
                          <td>{r.name}</td>
                          <td className="mono">{r.phone || '—'}</td>
                          <td>
                            <PriorityBadge priority={r.priority} score={r.score ?? r.priority_score} />
                          </td>
                          <td>{r.feedback || '—'}</td>
                          <td className="reason">{r.reason}</td>
                          <td>
                            <CRMStatusBadge status={r.crm_status} />
                          </td>
                          <td>{r.rtom_area || '—'}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <p className="fineprint">
              <CheckCircle2 size={14} /> Results use evidence-based AI/rule qualification
              per category with CRM integration.
            </p>
          </section>
        )}

        <footer>
          SLT Lead Qualification · Social Media-to-CRM Integration ·
          AI Enablement Platform · Review recommendations before contacting customers
        </footer>
      </main>
    </div>
  );
}