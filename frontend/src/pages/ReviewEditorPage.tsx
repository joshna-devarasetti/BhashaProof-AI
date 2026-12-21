import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  Check,
  CheckCheck,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Redo2,
  RotateCcw,
  Search,
  ShieldAlert,
  Undo2,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { DocumentPicker } from '../components/DocumentPicker';
import { CategoryBadge, StatusBadge } from '../components/StatusBadge';
import type { ProofreadingError, StructuredBlock } from '../types';

interface ReviewPayload {
  engine: string | null;
  source_language?: string | null;
  detected_languages?: { code: string; name: string; share: number }[];
  notes?: string[];
  counts: {
    total: number;
    pending: number;
    accepted: number;
    edited: number;
    rejected: number;
    protected: number;
  };
  can_undo: boolean;
  can_redo: boolean;
  errors: ProofreadingError[];
  blocks: StructuredBlock[];
}

const LANG_LABEL: Record<string, string> = {
  en: 'English',
  hi: 'Hindi',
  te: 'Telugu',
  bn: 'Bengali',
  as: 'Assamese',
};

function highlightClass(e: ProofreadingError, active: boolean) {
  let base = 'err-hl-usage';
  if (e.status === 'accepted' || e.status === 'edited') base = 'err-hl-resolved';
  else if (e.status === 'rejected') base = 'err-hl-rejected';
  else if (e.category === 'spelling') base = 'err-hl-spelling';
  else if (e.category === 'grammar' || e.category === 'sentence') base = 'err-hl-grammar';
  else if (e.category === 'punctuation' || e.category === 'capitalization') base = 'err-hl-punctuation';
  return `${base} cursor-pointer ${active ? 'ring-2 ring-[#17365D]' : ''}`;
}

export const ReviewEditorPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [docId, setDocId] = useState<number | null>(id ? Number(id) : null);
  const [data, setData] = useState<ReviewPayload | null>(null);
  const [selectedErrId, setSelectedErrId] = useState<number | null>(null);
  const [checkedIds, setCheckedIds] = useState<number[]>([]);
  const [manualText, setManualText] = useState('');
  const [editingMode, setEditingMode] = useState(false);
  const [blockEditId, setBlockEditId] = useState<string | null>(null);
  const [blockEditText, setBlockEditText] = useState('');
  const [search, setSearch] = useState('');
  const [catFilter, setCatFilter] = useState('');
  const [proofreadLang, setProofreadLang] = useState('auto');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const load = (targetId: number) => {
    setLoading(true);
    setError('');
    api
      .get<ReviewPayload>(`/api/documents/${targetId}/proofreading/errors`)
      .then((res) => {
        setData(res);
        if (res.errors.length > 0 && !res.errors.some((e) => e.id === selectedErrId)) {
          setSelectedErrId(res.errors[0].id);
          setManualText(res.errors[0].final_text ?? res.errors[0].suggested_text);
        }
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (id) setDocId(Number(id));
  }, [id]);

  useEffect(() => {
    if (docId) load(docId);
  }, [docId]);

  const errors = data?.errors || [];
  const filteredErrors = useMemo(() => {
    return errors.filter((e) => {
      if (catFilter && e.category !== catFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return `${e.original_text} ${e.suggested_text} ${e.explanation}`.toLowerCase().includes(q);
      }
      return true;
    });
  }, [errors, catFilter, search]);

  const activeError = errors.find((e) => e.id === selectedErrId) || null;

  useEffect(() => {
    if (activeError) {
      setManualText(activeError.final_text ?? activeError.suggested_text);
      setEditingMode(false);
    }
  }, [selectedErrId]);

  const doAction = async (errId: number, action: 'accept' | 'reject' | 'edit' | 'reset', customText?: string) => {
    if (!docId) return;
    setMsg('');
    setError('');
    try {
      await api.patch(`/api/documents/${docId}/proofreading/errors/${errId}`, {
        action,
        manual_text: customText,
      });
      load(docId);
      setEditingMode(false);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Action failed');
    }
  };

  const doBulk = async (action: 'accept' | 'reject' | 'accept_all' | 'reject_all') => {
    if (!docId) return;
    setMsg('');
    setError('');
    try {
      const res = await api.post<{ updated: number; skipped_protected: number }>(
        `/api/documents/${docId}/proofreading/bulk-action`,
        { error_ids: checkedIds, action, skip_protected: true }
      );
      setMsg(
        `Updated ${res.updated} suggestion(s).` +
          (res.skipped_protected > 0 ? ` Skipped ${res.skipped_protected} protected entity item(s) for manual verification.` : '')
      );
      setCheckedIds([]);
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Bulk action failed');
    }
  };

  const doUndoRedo = async (dir: 'undo' | 'redo') => {
    if (!docId) return;
    try {
      const res = await api.post<{ message: string }>(`/api/documents/${docId}/proofreading/${dir}`);
      setMsg(res.message);
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Nothing to undo/redo');
    }
  };

  const saveManualBlock = async () => {
    if (!docId || !blockEditId) return;
    try {
      await api.post(`/api/documents/${docId}/proofreading/manual-block-edit`, {
        block_id: blockEditId,
        new_text: blockEditText,
        note: 'Manual edit from Error Review Editor',
      });
      setMsg('Manual paragraph edit saved as a new version snapshot.');
      setBlockEditId(null);
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to save manual edit');
    }
  };

  const navError = (delta: number) => {
    if (filteredErrors.length === 0) return;
    const idx = filteredErrors.findIndex((e) => e.id === selectedErrId);
    const nextIdx = idx === -1 ? 0 : (idx + delta + filteredErrors.length) % filteredErrors.length;
    setSelectedErrId(filteredErrors[nextIdx].id);
  };

  const errorsByBlock = useMemo(() => {
    const map: Record<string, ProofreadingError[]> = {};
    errors.forEach((e) => {
      (map[e.block_id] ||= []).push(e);
    });
    return map;
  }, [errors]);

  const renderHighlightedBlock = (block: StructuredBlock) => {
    const text = block.text || '';
    const blockErrs = (errorsByBlock[block.id] || []).slice().sort((a, b) => a.start_offset - b.start_offset);
    if (blockErrs.length === 0) return text;

    const parts: React.ReactNode[] = [];
    let cursor = 0;
    blockErrs.forEach((err) => {
      const s = err.start_offset;
      const en = err.end_offset;
      if (s < cursor || s > text.length || en > text.length) return;
      if (s > cursor) parts.push(<span key={`t_${cursor}`}>{text.slice(cursor, s)}</span>);
      const displaySlice =
        err.status === 'accepted' || err.status === 'edited'
          ? err.final_text ?? err.suggested_text
          : text.slice(s, en);
      parts.push(
        <span
          key={`e_${err.id}`}
          onClick={() => setSelectedErrId(err.id)}
          title={`${err.category.toUpperCase()}: ${err.explanation}`}
          className={highlightClass(err, err.id === selectedErrId)}
        >
          {displaySlice}
        </span>
      );
      cursor = en;
    });
    if (cursor < text.length) parts.push(<span key={`end_${cursor}`}>{text.slice(cursor)}</span>);
    return parts;
  };

  const visibleBlocks = (data?.blocks || []).filter((b) => {
    if (!search.trim()) return true;
    return (b.text || '').toLowerCase().includes(search.toLowerCase());
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[#17365D]">Error Review &amp; Correction Editor</h1>
          <p className="text-sm text-[#667085]">
            Click highlighted text to inspect, accept, reject, or manually edit suggestions.
          </p>
        </div>
        {docId && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="gov-input w-40 py-1.5 text-xs"
              value={proofreadLang}
              onChange={(e) => setProofreadLang(e.target.value)}
              title="Manual language override for proofreading"
            >
              <option value="auto">Auto Detect</option>
              <option value="en">English (en)</option>
              <option value="hi">Hindi (hi)</option>
              <option value="te">Telugu (te)</option>
              <option value="bn">Bengali (bn)</option>
              <option value="as">Assamese (as)</option>
            </select>
            <button
              type="button"
              className="btn-secondary text-xs"
              onClick={async () => {
                setMsg('');
                setError('');
                try {
                  const res = await api.post<{ total_errors: number; engine: string }>(`/api/documents/${docId}/proofreading/run`, {
                    source_language: proofreadLang,
                    engine_preference: 'auto',
                    rerun: true,
                  });
                  setMsg(`Re-checked via ${res.engine}: ${res.total_errors} issue(s) found.`);
                  load(docId);
                } catch (e: unknown) {
                  setError(e instanceof Error ? e.message : 'Proofreading failed');
                }
              }}
            >
              Re-Run Proofreading
            </button>
            <Link to={`/translation/${docId}`} className="btn-secondary text-xs">Translate</Link>
            <Link to={`/corrected/${docId}`} className="btn-primary text-xs">Corrected Document</Link>
            <Link to={`/report/${docId}`} className="btn-secondary text-xs">Errors Report (PDF)</Link>
          </div>
        )}
      </div>

      <DocumentPicker
        selectedId={docId}
        onSelect={(newId) => {
          setDocId(newId);
          navigate(`/review/${newId}`, { replace: true });
        }}
      />

      {/* Transparent detected-language & capability notes */}
      {data?.notes && data.notes.length > 0 && (
        <div className="p-3 rounded border border-[#C7D7FE] bg-[#EFF4FF] text-[#17365D] text-xs space-y-0.5">
          <div className="font-semibold">
            Detected Language(s):{' '}
            {data.detected_languages?.length
              ? data.detected_languages.map((l) => `${l.name} (${Math.round(l.share * 100)}%)`).join(', ')
              : LANG_LABEL[data.source_language || ''] || data.source_language || 'Auto'}{' '}
            • Engine: {data.engine || 'local'}
          </div>
          {data.notes.map((n, i) => (
            <div key={i}>• {n}</div>
          ))}
        </div>
      )}

      {/* Legend + Toolbar */}
      <div className="gov-card p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="font-semibold text-[#17365D]">Highlight Legend:</span>
          <span className="err-hl-spelling">Spelling</span>
          <span className="err-hl-grammar">Grammar / Sentence</span>
          <span className="err-hl-punctuation">Punctuation / Caps</span>
          <span className="err-hl-usage">Usage / Repetition / Script</span>
          <span className="err-hl-resolved">Approved</span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" className="btn-secondary py-1 px-2 text-xs" onClick={() => doUndoRedo('undo')} disabled={!data?.can_undo}>
            <Undo2 className="w-3.5 h-3.5" /> Undo
          </button>
          <button type="button" className="btn-secondary py-1 px-2 text-xs" onClick={() => doUndoRedo('redo')} disabled={!data?.can_redo}>
            <Redo2 className="w-3.5 h-3.5" /> Redo
          </button>
          <button type="button" className="btn-secondary py-1 px-2 text-xs" onClick={() => navError(-1)} disabled={filteredErrors.length === 0}>
            <ChevronLeft className="w-3.5 h-3.5" /> Prev
          </button>
          <button type="button" className="btn-secondary py-1 px-2 text-xs" onClick={() => navError(1)} disabled={filteredErrors.length === 0}>
            Next <ChevronRight className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            className="btn-secondary py-1 px-2 text-xs"
            onClick={() => doBulk('accept')}
            disabled={checkedIds.length === 0}
          >
            Accept Selected ({checkedIds.length})
          </button>
          <button
            type="button"
            className="btn-success py-1 px-2.5 text-xs"
            onClick={() => doBulk('accept_all')}
            disabled={!data?.counts.pending}
          >
            <CheckCheck className="w-3.5 h-3.5" /> Accept All Pending
          </button>
          <button
            type="button"
            className="btn-danger py-1 px-2.5 text-xs"
            onClick={() => doBulk('reject_all')}
            disabled={!data?.counts.pending}
          >
            <X className="w-3.5 h-3.5" /> Reject All
          </button>
        </div>
      </div>

      {/* Search & Category filter */}
      <div className="flex flex-wrap gap-2 items-center">
        <div className="relative flex-1 min-w-[200px] max-w-md">
          <Search className="w-4 h-4 text-[#667085] absolute left-2.5 top-2.5" />
          <input
            className="gov-input pl-8 py-1.5"
            placeholder="Search text or errors within document..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select className="gov-input w-48 py-1.5" value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
          <option value="">All Categories</option>
          <option value="spelling">Spelling</option>
          <option value="grammar">Grammar</option>
          <option value="punctuation">Punctuation</option>
          <option value="capitalization">Capitalization</option>
          <option value="usage">Word Usage</option>
          <option value="repetition">Repetition</option>
          <option value="script">Script Consistency</option>
        </select>
      </div>

      {msg && <div className="p-2.5 rounded border border-[#ABEFC6] bg-[#ECFDF3] text-[#218653] text-xs">{msg}</div>}
      {error && (
        <div className="p-2.5 rounded border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-xs flex items-center gap-1.5">
          <AlertCircle className="w-4 h-4" /> {error}
        </div>
      )}

      {loading && <div className="gov-card p-6 text-sm text-[#667085]">Loading editor...</div>}

      {!loading && data && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Interactive Document Canvas */}
          <div className="xl:col-span-7 gov-card overflow-hidden">
            <div className="px-4 py-2.5 bg-[#F5F6F8] border-b border-[#E1E5EA] flex items-center justify-between text-xs">
              <span className="font-semibold text-[#17365D]">Document Text with Inline Highlights</span>
              <span className="text-[#667085]">{data.counts.accepted + data.counts.edited}/{data.counts.total} resolved</span>
            </div>
            <div className="p-5 space-y-4 max-h-[620px] overflow-y-auto bg-white">
              {visibleBlocks.length === 0 ? (
                <div className="text-sm text-[#667085] text-center py-8">No matching text blocks found.</div>
              ) : (
                visibleBlocks.map((b) => (
                  <div key={b.id} className="group border border-transparent hover:border-[#E1E5EA] rounded p-2 transition-colors">
                    <div className="flex items-center justify-between text-[10.5px] text-[#667085] mb-1">
                      <span className="uppercase">{b.type.replace('_', ' ')} • Page {b.page_number}</span>
                      <button
                        type="button"
                        className="opacity-0 group-hover:opacity-100 text-[#315B85] hover:underline flex items-center gap-1"
                        onClick={() => { setBlockEditId(b.id); setBlockEditText(b.text); }}
                      >
                        <Edit3 className="w-3 h-3" /> Edit block manually
                      </button>
                    </div>
                    {blockEditId === b.id ? (
                      <div className="space-y-2">
                        <textarea
                          rows={4}
                          className="gov-input doc-script-text"
                          value={blockEditText}
                          onChange={(e) => setBlockEditText(e.target.value)}
                        />
                        <div className="flex gap-2 justify-end">
                          <button className="btn-secondary text-xs py-1" onClick={() => setBlockEditId(null)}>Cancel</button>
                          <button className="btn-primary text-xs py-1" onClick={saveManualBlock}>Save Block Edit</button>
                        </div>
                      </div>
                    ) : (
                      <div
                        className={`doc-script-text text-[14.5px] whitespace-pre-wrap ${
                          b.type === 'heading' ? 'font-semibold text-[#17365D] text-[17px]' : 'text-[#252B33]'
                        }`}
                      >
                        {renderHighlightedBlock(b)}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Right Correction Panel + Suggestions List */}
          <div className="xl:col-span-5 space-y-4">
            {/* Active Error Card */}
            <div className="gov-card p-4">
              <h2 className="text-[15px] font-semibold text-[#17365D] mb-3">Selected Correction Details</h2>
              {!activeError ? (
                <div className="text-xs text-[#667085] py-4">
                  Select any highlighted phrase in the document or from the list below.
                </div>
              ) : (
                <div className="space-y-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <CategoryBadge category={activeError.category} />
                      <StatusBadge value={activeError.status} />
                      <span className="px-2 py-0.5 text-[11px] font-medium rounded border border-[#E1E5EA] bg-[#F5F6F8] text-[#17365D]">
                        {LANG_LABEL[activeError.language] || activeError.language.toUpperCase()}
                      </span>
                    </div>
                    <span className="text-xs text-[#667085]">
                      Page {activeError.page_number}
                      {activeError.confidence != null ? ` • ${Math.round(activeError.confidence * 100)}% conf.` : ''}
                    </span>
                  </div>

                  {activeError.is_protected_entity && (
                    <div className="p-2.5 rounded border border-[#FEDF89] bg-[#FFFAEB] text-[#B54708] text-xs flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>
                        <strong>Protected Entity ({activeError.protected_entity_reason}):</strong> Verify carefully before accepting. Skipped by bulk auto-accept.
                      </span>
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-2">
                    <div className="p-2.5 rounded border border-[#FECDCA] bg-[#FEF3F2]">
                      <div className="text-[10.5px] uppercase font-semibold text-[#B42318] mb-0.5">Original Text</div>
                      <div className="doc-script-text font-medium break-words">{activeError.original_text}</div>
                    </div>
                    <div className="p-2.5 rounded border border-[#ABEFC6] bg-[#ECFDF3]">
                      <div className="text-[10.5px] uppercase font-semibold text-[#218653] mb-0.5">Suggested</div>
                      <div className="doc-script-text font-medium break-words">{activeError.suggested_text}</div>
                    </div>
                  </div>

                  <div className="text-xs text-[#475467] bg-[#F5F6F8] p-2.5 rounded border border-[#E1E5EA]">
                    <strong>Explanation:</strong> {activeError.explanation}
                  </div>

                  {editingMode ? (
                    <div className="space-y-2">
                      <label className="text-xs font-medium text-[#17365D]">Enter Manual Correction:</label>
                      <input
                        className="gov-input doc-script-text"
                        value={manualText}
                        onChange={(e) => setManualText(e.target.value)}
                      />
                      <div className="flex gap-2 justify-end">
                        <button className="btn-secondary text-xs py-1" onClick={() => setEditingMode(false)}>Cancel</button>
                        <button className="btn-primary text-xs py-1" onClick={() => doAction(activeError.id, 'edit', manualText)}>
                          Save Manual Correction
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className="btn-success text-xs py-1.5" onClick={() => doAction(activeError.id, 'accept')}>
                        <Check className="w-3.5 h-3.5" /> Accept
                      </button>
                      <button type="button" className="btn-danger text-xs py-1.5" onClick={() => doAction(activeError.id, 'reject')}>
                        <X className="w-3.5 h-3.5" /> Reject
                      </button>
                      <button type="button" className="btn-secondary text-xs py-1.5" onClick={() => setEditingMode(true)}>
                        <Edit3 className="w-3.5 h-3.5" /> Edit Manually
                      </button>
                      {activeError.status !== 'pending' && (
                        <button type="button" className="btn-secondary text-xs py-1.5" onClick={() => doAction(activeError.id, 'reset')}>
                          <RotateCcw className="w-3.5 h-3.5" /> Reset
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Error queue list */}
            <div className="gov-card overflow-hidden">
              <div className="px-4 py-2.5 bg-[#F5F6F8] border-b border-[#E1E5EA] flex items-center justify-between text-xs">
                <span className="font-semibold text-[#17365D]">Suggestions ({filteredErrors.length})</span>
                <label className="flex items-center gap-1.5 cursor-pointer text-[#475467]">
                  <input
                    type="checkbox"
                    checked={filteredErrors.length > 0 && checkedIds.length === filteredErrors.length}
                    onChange={(e) => setCheckedIds(e.target.checked ? filteredErrors.map((x) => x.id) : [])}
                  />
                  Select all
                </label>
              </div>
              <div className="max-h-[340px] overflow-y-auto divide-y divide-[#E1E5EA]">
                {filteredErrors.map((e) => (
                  <div
                    key={e.id}
                    onClick={() => setSelectedErrId(e.id)}
                    className={`p-3 flex items-start gap-2.5 cursor-pointer hover:bg-[#F9FAFB] ${
                      e.id === selectedErrId ? 'bg-[#EFF4FF]' : ''
                    }`}
                  >
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={checkedIds.includes(e.id)}
                      onClick={(ev) => ev.stopPropagation()}
                      onChange={(ev) =>
                        setCheckedIds((prev) => (ev.target.checked ? [...prev, e.id] : prev.filter((x) => x !== e.id)))
                      }
                    />
                    <div className="min-w-0 flex-1 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[#B42318] doc-script-text truncate">{e.original_text}</span>
                        <StatusBadge value={e.status} />
                      </div>
                      <div className="text-[#218653] doc-script-text truncate">→ {e.final_text ?? e.suggested_text}</div>
                      <div className="text-[11px] text-[#667085] mt-0.5 flex items-center gap-1.5">
                        <span>p.{e.page_number}</span>
                        <span>•</span>
                        <span className="capitalize">{e.category}</span>
                        {e.is_protected_entity && <span className="text-[#B54708] font-medium">• Protected</span>}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
