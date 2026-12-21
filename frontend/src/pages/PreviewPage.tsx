import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AlertCircle, Download, Edit3, FileCheck2, RefreshCw } from 'lucide-react';
import { api, withAuthTokenUrl } from '../api/client';
import { DocumentPicker } from '../components/DocumentPicker';
import { StatusBadge } from '../components/StatusBadge';
import type { DocumentAsset, ExtractedTable, StructuredBlock } from '../types';

interface PreviewPayload {
  document: {
    id: number;
    title: string;
    original_filename: string;
    file_extension: string;
    status: string;
    reference_number?: string;
    department: string;
    source_language?: string;
    page_count: number;
    corrected_format?: string;
    reconstruction_notes: string[];
    has_corrected_file: boolean;
  };
  blocks: StructuredBlock[];
  changed_block_ids: string[];
  tables: ExtractedTable[];
  headers: string[];
  footers: string[];
  assets: DocumentAsset[];
  stats: {
    total_errors: number;
    accepted: number;
    edited: number;
    rejected: number;
    pending: number;
    changed_blocks: number;
  };
}

export const PreviewPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [docId, setDocId] = useState<number | null>(id ? Number(id) : null);
  const [data, setData] = useState<PreviewPayload | null>(null);
  const [outFmt, setOutFmt] = useState('original');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editVal, setEditVal] = useState('');
  const [reconstructing, setReconstructing] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [showDiffHighlight, setShowDiffHighlight] = useState(true);

  const load = (targetId: number) => {
    setError('');
    api.get<PreviewPayload>(`/api/documents/${targetId}/outputs/preview`).then(setData).catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (id) setDocId(Number(id));
  }, [id]);

  useEffect(() => {
    if (docId) load(docId);
  }, [docId]);

  const reconstruct = async () => {
    if (!docId) return;
    setReconstructing(true);
    setMsg('');
    setError('');
    try {
      const res = await api.post<{ format: string; changed_blocks: number; notes: string[] }>(
        `/api/documents/${docId}/outputs/reconstruct`,
        { output_format: outFmt }
      );
      setMsg(`Reconstructed corrected document (${res.format.toUpperCase()}) with ${res.changed_blocks} updated block(s).`);
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Reconstruction failed');
    } finally {
      setReconstructing(false);
    }
  };

  const downloadCorrected = async () => {
    if (!docId || !data) return;
    setDownloading(true);
    setError('');
    try {
      await api.downloadFile(
        `/api/documents/${docId}/outputs/corrected/download?output_format=${encodeURIComponent(outFmt)}`,
        `${data.document.title}_corrected`
      );
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Download failed');
    } finally {
      setDownloading(false);
    }
  };

  const saveEdit = async () => {
    if (!docId || !editingId) return;
    try {
      await api.post(`/api/documents/${docId}/proofreading/manual-block-edit`, {
        block_id: editingId,
        new_text: editVal,
        note: 'Pre-download edit from Corrected Document Preview',
      });
      setEditingId(null);
      setMsg('Manual edit applied and saved to version history.');
      load(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to save edit');
    }
  };

  const changedSet = new Set(data?.changed_block_ids || []);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[#17365D]">Corrected Document Preview &amp; Download</h1>
          <p className="text-sm text-[#667085]">
            Reconstruct the corrected document from the original source file preserving images, logos, stamps, signatures, tables, headers, and footers.
          </p>
        </div>
        {docId && (
          <Link to={`/report/${docId}`} className="btn-secondary text-xs">
            View Errors Report (PDF) →
          </Link>
        )}
      </div>

      <DocumentPicker
        selectedId={docId}
        onSelect={(newId) => {
          setDocId(newId);
          navigate(`/corrected/${newId}`, { replace: true });
        }}
      />

      {error && (
        <div className="p-3 rounded border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-sm flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {msg && <div className="p-3 rounded border border-[#ABEFC6] bg-[#ECFDF3] text-[#218653] text-sm">{msg}</div>}

      {data && (
        <>
          {/* Action bar */}
          <div className="gov-card p-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <span>Status: <StatusBadge value={data.document.status} /></span>
              <span>Applied: <strong className="text-[#218653]">{data.stats.accepted + data.stats.edited}</strong></span>
              <span>Rejected: <strong>{data.stats.rejected}</strong></span>
              <span>Pending: <strong className="text-[#D99A24]">{data.stats.pending}</strong></span>
              <span>Updated blocks: <strong>{data.stats.changed_blocks}</strong></span>
              <label className="flex items-center gap-1.5 cursor-pointer ml-2">
                <input type="checkbox" checked={showDiffHighlight} onChange={(e) => setShowDiffHighlight(e.target.checked)} />
                Highlight updated blocks
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select className="gov-input w-44 py-1.5 text-xs" value={outFmt} onChange={(e) => setOutFmt(e.target.value)}>
                <option value="original">Original Format ({data.document.file_extension.toUpperCase()})</option>
                <option value="docx">Export as DOCX</option>
                <option value="pdf">Export as PDF</option>
                <option value="txt">Export as TXT (UTF-8)</option>
              </select>
              <button type="button" className="btn-secondary text-xs" onClick={reconstruct} disabled={reconstructing}>
                <RefreshCw className={`w-3.5 h-3.5 ${reconstructing ? 'animate-spin' : ''}`} />
                {reconstructing ? 'Reconstructing...' : 'Rebuild Corrected File'}
              </button>
              <button type="button" className="btn-primary text-xs" onClick={downloadCorrected} disabled={downloading}>
                <Download className="w-3.5 h-3.5" />
                {downloading ? 'Preparing...' : 'Download Corrected Document'}
              </button>
            </div>
          </div>

          {data.document.reconstruction_notes?.length > 0 && (
            <div className="p-3 rounded border border-[#C7D7FE] bg-[#EFF4FF] text-[#17365D] text-xs space-y-0.5">
              {data.document.reconstruction_notes.map((n, i) => <div key={i}>• {n}</div>)}
            </div>
          )}

          {/* Paper preview */}
          <div className="gov-card max-w-4xl mx-auto p-8 sm:p-10 bg-white space-y-5 shadow-sm">
            {data.headers.length > 0 && (
              <div className="text-center text-xs text-[#667085] border-b border-[#E1E5EA] pb-2 doc-script-text">
                {data.headers.join(' | ')}
              </div>
            )}

            {/* Top logos */}
            {data.assets.filter((a) => a.asset_type === 'logo').map((a) => (
              <div key={a.id} className="flex justify-center">
                <img
                  src={withAuthTokenUrl(`/api/documents/${docId}/assets/${a.id}`)}
                  alt={a.label || 'Logo'}
                  className="max-h-24 object-contain"
                />
              </div>
            ))}

            {/* Body blocks */}
            <div className="space-y-4">
              {data.blocks
                .filter((b) => !['header', 'footer', 'table_cell'].includes(b.type))
                .map((b) => {
                  const isChanged = changedSet.has(b.id);
                  return (
                    <div
                      key={b.id}
                      className={`group relative rounded px-2 py-1 ${
                        showDiffHighlight && isChanged ? 'bg-[#ECFDF3] border-l-2 border-[#218653]' : ''
                      }`}
                    >
                      {editingId === b.id ? (
                        <div className="space-y-2 py-1">
                          <textarea
                            rows={4}
                            className="gov-input doc-script-text"
                            value={editVal}
                            onChange={(e) => setEditVal(e.target.value)}
                          />
                          <div className="flex justify-end gap-2">
                            <button className="btn-secondary text-xs py-1" onClick={() => setEditingId(null)}>Cancel</button>
                            <button className="btn-primary text-xs py-1" onClick={saveEdit}>Save Change</button>
                          </div>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => { setEditingId(b.id); setEditVal(b.text); }}
                            className="opacity-0 group-hover:opacity-100 absolute right-1 top-1 text-[11px] text-[#315B85] bg-white border border-[#E1E5EA] rounded px-1.5 py-0.5 flex items-center gap-1"
                          >
                            <Edit3 className="w-3 h-3" /> Edit
                          </button>
                          <div
                            className={`doc-script-text whitespace-pre-wrap ${
                              b.type === 'heading'
                                ? 'text-[18px] font-semibold text-[#17365D]'
                                : b.type === 'list_item'
                                ? 'pl-5 text-[14.5px]'
                                : b.type === 'footnote'
                                ? 'text-xs text-[#667085]'
                                : 'text-[14.5px] text-[#252B33]'
                            }`}
                          >
                            {b.type === 'list_item' ? `• ${b.text}` : b.text}
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
            </div>

            {/* Preserved tables */}
            {data.tables.map((tb) => (
              <div key={tb.id} className="overflow-x-auto my-4">
                <table className="gov-table border border-[#CBD2D9] text-xs">
                  <tbody>
                    {tb.rows.map((row, ri) => (
                      <tr key={ri} className={ri === 0 ? 'bg-[#17365D] text-white font-semibold' : ''}>
                        {row.map((cell, ci) => (
                          <td key={ci} className="border border-[#CBD2D9] doc-script-text">{cell}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}

            {/* Preserved signatures / stamps / images */}
            {data.assets.filter((a) => a.asset_type !== 'logo').length > 0 && (
              <div className="pt-4 border-t border-[#E1E5EA] grid grid-cols-2 sm:grid-cols-3 gap-4">
                {data.assets.filter((a) => a.asset_type !== 'logo').map((a) => (
                  <div key={a.id} className="border border-[#E1E5EA] rounded p-2 text-center bg-[#FAFAFA]">
                    <img
                      src={withAuthTokenUrl(`/api/documents/${docId}/assets/${a.id}`)}
                      alt={a.label || a.asset_type}
                      className="max-h-28 mx-auto object-contain mb-1"
                    />
                    <div className="text-[11px] text-[#667085]">{a.label || a.asset_type} (Preserved)</div>
                  </div>
                ))}
              </div>
            )}

            {data.footers.length > 0 && (
              <div className="text-center text-xs text-[#667085] border-t border-[#E1E5EA] pt-2 doc-script-text">
                {data.footers.join(' | ')}
              </div>
            )}

            {data.blocks.length === 0 && data.assets.length === 0 && (
              <div className="text-center py-8 text-sm text-[#667085] flex flex-col items-center gap-2">
                <FileCheck2 className="w-7 h-7 text-[#98A2B3]" />
                <span>No extracted content available to preview yet.</span>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
