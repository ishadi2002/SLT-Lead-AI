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
  Radio,
  RefreshCw,
} from 'lucide-react';
import { useMsal } from '@azure/msal-react';

const BASE = 'http://127.0.0.1:8000';
const WEBHOOK_ENDPOINT_CANDIDATES = [
  '/api/webhook/facebook/leads',
  '/api/leads/facebook',
  '/api/leads',
];

const categoryDefs = [
  { key: 'education', name: 'Education', icon: GraduationCap },
  { key: 'business', name: 'Business', icon: BriefcaseBusiness },
  { key: 'broadband', name: 'Broadband', icon: Wifi },
];

export function SLTMobitelLogo() {
  return (
    <svg
      viewBox="0 0 215 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      style={{ height: '42px', width: 'auto', display: 'block', flexShrink: 0 }}
      aria-label="SLTMOBITEL"
    >
      {/* Top-left slanted bars */}
      <rect
        x="18"
        y="4"
        width="5.2"
        height="19"
        rx="2.6"
        transform="rotate(28 18 4)"
        fill="#004C97"
      />
      <rect
        x="29"
        y="6"
        width="5.2"
        height="21"
        rx="2.6"
        transform="rotate(28 29 6)"
        fill="#00AEEF"
      />
      <rect
        x="23"
        y="17"
        width="5.2"
        height="19"
        rx="2.6"
        transform="rotate(28 23 17)"
        fill="#58B947"
      />
      <rect
        x="34"
        y="19"
        width="5.2"
        height="12"
        rx="2.6"
        transform="rotate(28 34 19)"
        fill="#003B73"
      />

      {/* SLTMOBITEL Wordmark */}
      <text
        x="34"
        y="53"
        fontFamily="'Inter', 'Segoe UI', Arial, sans-serif"
        fontWeight="800"
        fontSize="24"
        letterSpacing="0.5"
      >
        <tspan fill="#004C97">SLT</tspan>
        <tspan fill="#58B947">MOBITEL</tspan>
      </text>
    </svg>
  );
}

function normalizeWebhookLeads(payload) {
  const rawList = Array.isArray(payload)
    ? payload
    : Array.isArray(payload?.leads)
    ? payload.leads
    : Array.isArray(payload?.items)
    ? payload.items
    : Array.isArray(payload?.rows)
    ? payload.rows
    : [];

  return rawList.map((item, idx) => {
    const original =
      item?.original && typeof item.original === 'object'
        ? item.original
        : {
            leadgen_id: item?.leadgen_id || item?.id || '',
            form_id: item?.form_id || '',
            ad_id: item?.ad_id || '',
            page_id: item?.page_id || '',
            email: item?.email || '',
          };

    const feedbackParts = [
      item?.feedback,
      item?.message,
      item?.form_name ? `Form: ${item.form_name}` : '',
      item?.leadgen_id ? `Lead ID: ${item.leadgen_id}` : '',
      original?.['Customer Feedback'],
      original?.['Feedback'],
      original?.['Column G'],
      original?.['Column H'],
      original?.['Column I'],
      original?.['2nd Call Remarks'],
    ].filter(Boolean);

    return {
      id: item?.id || item?.leadgen_id || `webhook-${idx}`,
      sheet: item?.sheet || item?.source || 'Meta Webhook',
      row: item?.row ?? idx + 1,
      category: (item?.category || '').toLowerCase(),
      name:
        item?.name ||
        item?.full_name ||
        original?.full_name ||
        original?.name ||
        'Meta Lead',
      phone:
        item?.phone ||
        item?.phone_number ||
        original?.phone_number ||
        original?.phone ||
        '',
      reason:
        item?.reason ||
        item?.qualification_reason ||
        item?.status ||
        'Received via Meta Webhook',
      feedback: feedbackParts.join(' | ') || '—',
      received_at:
        item?.received_at ||
        item?.created_at ||
        item?.created_time ||
        '',
      original,
    };
  });
}

export default function App() {
  const { accounts } = useMsal();
  const account = accounts[0];
  const userName = account?.name || '';
  const userEmail = account?.username || '';
  const initial = (userName || userEmail || '?').trim().charAt(0).toUpperCase();

  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const accountMenuRef = useRef(null);

  const [category, setCategory] = useState('education');
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [showOriginal, setShowOriginal] = useState(false);
  const [sheet, setSheet] = useState('all');

  // Webhook live leads state
  const [webhookLeads, setWebhookLeads] = useState([]);
  const [loadingWebhook, setLoadingWebhook] = useState(false);
  const [webhookStatus, setWebhookStatus] = useState('idle'); // 'idle' | 'live' | 'unavailable'
  const [lastSyncedAt, setLastSyncedAt] = useState('');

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

  const fetchWebhookLeads = useCallback(async (isSilent = false) => {
    if (!isSilent) setLoadingWebhook(true);
    try {
      for (const path of WEBHOOK_ENDPOINT_CANDIDATES) {
        const res = await fetch(`${BASE}${path}`);
        if (res.ok) {
          const data = await res.json();
          const normalized = normalizeWebhookLeads(data);
          setWebhookLeads(normalized);
          setWebhookStatus('live');
          setLastSyncedAt(new Date().toLocaleTimeString());
          return;
        }
      }
      setWebhookStatus('unavailable');
    } catch {
      setWebhookStatus('unavailable');
    } finally {
      if (!isSilent) setLoadingWebhook(false);
    }
  }, []);

  useEffect(() => {
    fetchWebhookLeads(false);
    const interval = setInterval(() => {
      fetchWebhookLeads(true);
    }, 8000);
    return () => clearInterval(interval);
  }, [fetchWebhookLeads]);

  const reset = () => {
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

  const combinedRows = [
    ...(result?.rows || []).map((r, idx) => ({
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
    })),
    ...webhookLeads.filter(
      (w) => !w.category || w.category === category.toLowerCase()
    ),
  ];

  const sheets = [...new Set(combinedRows.map((x) => x.sheet).filter(Boolean))];

  const shown = combinedRows.filter((row) => {
    const sheetMatches = sheet === 'all' || row.sheet === sheet;
    const searchTarget = [
      row.name,
      row.phone,
      row.reason,
      row.feedback,
      row.sheet,
      ...Object.values(row.original || {}),
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();

    return sheetMatches && searchTarget.includes(query.toLowerCase());
  });

  const columns = [...new Set(shown.flatMap((x) => Object.keys(x.original || {})))];
  const hasAnyTableData = Boolean(result) || webhookLeads.length > 0;

  const totalAnalyzedDisplay =
    (result?.total_rows ?? 0) + webhookLeads.length;
  const topLeadsDisplay =
    (result?.top_leads ?? 0) + webhookLeads.length;

  return (
    <div className="page">
      <header className="topbar">
        <SLTMobitelLogo />
        <div>
          <strong>Lead Qualification</strong>
          <div className="subtle">Meta Campaign & Webhook Lead Review</div>
        </div>
        <span className="topright">
          {webhookStatus === 'live'
            ? 'WEBHOOK LIVE · LOCAL QUALIFICATION'
            : 'WEBHOOK READY · LOCAL QUALIFICATION'}
        </span>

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
            <h1>Find your best leads.</h1>
            <p>
              Upload a weekly Excel file or receive live Meta webhook leads,
              choose the campaign category, and review or export top leads with
              their details and clear selection reasons.
            </p>
          </div>
          <div className="introicon">
            <ShieldCheck size={32} />
          </div>
        </div>

        <form onSubmit={analyze} className="panel">
          <div className="sectiontitle">Select campaign category</div>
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
                    reset();
                  }}
                >
                  <I size={22} />
                  <strong>{d.name}</strong>
                </button>
              );
            })}
          </div>

          <div className="sectiontitle mt">
            Upload weekly Excel workbook or sync live webhook leads
          </div>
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
            <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
              <button
                type="button"
                className="secondary"
                onClick={() => fetchWebhookLeads(false)}
                disabled={loadingWebhook}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  padding: '10px 14px',
                  borderRadius: '10px',
                  border: '1px solid #cbd5e1',
                  background: '#ffffff',
                  color: '#0f172a',
                  fontWeight: 500,
                  cursor: 'pointer',
                  whiteSpace: 'nowrap',
                }}
              >
                <RefreshCw size={16} style={{ flexShrink: 0 }} />
                <span>{loadingWebhook ? 'Syncing Webhook…' : 'Sync Webhook Leads'}</span>
              </button>
              <button
                type="submit"
                disabled={busy || !file}
                className="primary"
              >
                <Search size={17} />
                {busy ? 'Analyzing…' : 'Find Top Leads'}
              </button>
            </div>
          </div>

          <div
            style={{
              marginTop: '12px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: '8px',
              fontSize: '0.875rem',
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
              <Radio size={15} />
              <strong>Meta Webhook Feed:</strong>{' '}
              {webhookLeads.length > 0
                ? `${webhookLeads.length} live webhook lead(s) received`
                : webhookStatus === 'live'
                ? 'Connected — waiting for incoming Meta webhook leads'
                : 'Endpoint ready on /api/webhook/facebook — waiting for live leads'}
            </span>
            {lastSyncedAt && (
              <span className="subtle">Last checked: {lastSyncedAt}</span>
            )}
          </div>

          {error && (
            <div role="alert" className="alert">
              <AlertTriangle size={17} />
              {error}
            </div>
          )}
        </form>

        {hasAnyTableData && (
          <section className="panel results">
            <div className="resulthead">
              <div>
                <div className="sectiontitle">Top lead results</div>
                <p className="subtle">
                  Includes Excel analysis results and live Meta webhook leads.
                </p>
              </div>
              {result && (
                <button className="download" onClick={download}>
                  <Download size={18} /> Download Excel
                </button>
              )}
            </div>

            <div className="metrics">
              <div>
                <small>Rows / webhook leads</small>
                <strong>{totalAnalyzedDisplay}</strong>
              </div>
              <div>
                <small>Unique leads</small>
                <strong>{(result?.unique_rows ?? 0) + webhookLeads.length}</strong>
              </div>
              <div className="topmetric">
                <small>Top leads selected</small>
                <strong>{topLeadsDisplay}</strong>
              </div>
              <div>
                <small>Not selected</small>
                <strong>{result?.excluded_rows ?? 0}</strong>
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
                placeholder="Search customer, phone, feedback, webhook source…"
              />
              <select
                aria-label="Filter worksheet"
                value={sheet}
                onChange={(e) => setSheet(e.target.value)}
              >
                <option value="all">All sources / sheets</option>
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
                        <th>Why Top Lead?</th>
                      </>
                    ) : (
                      <>
                        <th>Source</th>
                        <th>Name</th>
                        <th>Phone</th>
                        <th>Original feedback</th>
                        <th>Why Top Lead?</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r, i) => (
                    <tr key={r.id || `${r.sheet}-${r.row}-${i}`}>
                      {showOriginal ? (
                        <>
                          {columns.map((c) => (
                            <td key={c}>{r.original?.[c] || '—'}</td>
                          ))}
                          <td className="reason">{r.reason}</td>
                        </>
                      ) : (
                        <>
                          <td>
                            <span className="pill">{r.sheet}</span>
                          </td>
                          <td>{r.name}</td>
                          <td className="mono">{r.phone || '—'}</td>
                          <td>{r.feedback || '—'}</td>
                          <td className="reason">{r.reason}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
              {shown.length === 0 && (
                <div className="empty">
                  No leads match this filter. If no top leads were found, review
                  source feedback and qualification criteria.
                </div>
              )}
            </div>

            <p className="fineprint">
              <CheckCircle2 size={14} /> Results use separate evidence-based
              rules per category across uploaded Excel files and Meta webhook
              leads.
            </p>
          </section>
        )}

        <footer>
          SLT Lead Qualification MVP · Local processing · Review AI/rule
          recommendations before contacting customers
        </footer>
      </main>
    </div>
  );
}