import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  Languages,
  RefreshCw,
  Trash2,
  Upload,
} from 'lucide-react';
import { api } from '../api/client';
import { ConfirmModal } from '../components/ConfirmModal';
import { LanguageSelect } from '../components/LanguageSelect';
import type { DocumentItem } from '../types';

const ALLOWED_EXTS = ['.pdf', '.docx', '.doc', '.txt', '.pptx', '.xlsx', '.jpg', '.jpeg', '.png', '.rtf', '.odt'];
const MAX_MB = 50;

interface QueuedFile {
  id: string;
  file: File;
  title: string;
  progress: number;
  status: 'ready' | 'uploading' | 'done' | 'error';
  error?: string;
  uploadedDoc?: DocumentItem;
}

export const UploadPage: React.FC = () => {
  const inputRef = useRef<HTMLInputElement>(null);
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const replaceTargetId = useRef<string | null>(null);

  const [queue, setQueue] = useState<QueuedFile[]>([]);
  const [recentDocs, setRecentDocs] = useState<DocumentItem[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [sourceLang, setSourceLang] = useState('auto');
  const [globalError, setGlobalError] = useState('');
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);

  const loadDocs = () => {
    api
      .get<{ items: DocumentItem[] }>('/api/documents?page_size=30')
      .then((res) => setRecentDocs(res.items))
      .catch(() => {});
  };

  useEffect(() => {
    loadDocs();
  }, []);

  const validateAndAdd = (files: FileList | File[]) => {
    setGlobalError('');
    const next: QueuedFile[] = [];
    Array.from(files).forEach((f) => {
      const ext = '.' + (f.name.split('.').pop() || '').toLowerCase();
      if (!ALLOWED_EXTS.includes(ext)) {
        next.push({
          id: `${Date.now()}_${Math.random()}`,
          file: f,
          title: f.name.replace(/\.[^/.]+$/, ''),
          progress: 0,
          status: 'error',
          error: `Unsupported format '${ext}'. Allowed: ${ALLOWED_EXTS.join(', ')}`,
        });
      } else if (f.size > MAX_MB * 1024 * 1024) {
        next.push({
          id: `${Date.now()}_${Math.random()}`,
          file: f,
          title: f.name.replace(/\.[^/.]+$/, ''),
          progress: 0,
          status: 'error',
          error: `File size exceeds ${MAX_MB} MB limit.`,
        });
      } else {
        next.push({
          id: `${Date.now()}_${Math.random()}`,
          file: f,
          title: f.name.replace(/\.[^/.]+$/, ''),
          progress: 0,
          status: 'ready',
        });
      }
    });
    setQueue((q) => [...q, ...next]);
  };

  const handleReplace = (file: File) => {
    const tid = replaceTargetId.current;
    if (!tid) return;
    const ext = '.' + (file.name.split('.').pop() || '').toLowerCase();
    const isValid = ALLOWED_EXTS.includes(ext) && file.size <= MAX_MB * 1024 * 1024;
    setQueue((q) =>
      q.map((item) =>
        item.id === tid
          ? {
              ...item,
              file,
              title: file.name.replace(/\.[^/.]+$/, ''),
              progress: 0,
              status: isValid ? 'ready' : 'error',
              error: isValid ? undefined : `Invalid replacement file (${ext}).`,
            }
          : item
      )
    );
  };

  const uploadSingle = async (item: QueuedFile) => {
    setQueue((q) => q.map((x) => (x.id === item.id ? { ...x, status: 'uploading', progress: 10, error: undefined } : x)));
    const fd = new FormData();
    fd.append('file', item.file);
    fd.append('title', item.title);
    fd.append('source_language', sourceLang);
    fd.append('auto_extract', 'true');
    try {
      const doc = await api.uploadWithProgress<DocumentItem>('/api/documents/upload', fd, (pct) => {
        setQueue((q) => q.map((x) => (x.id === item.id ? { ...x, progress: Math.max(pct, 10) } : x)));
      });
      setQueue((q) => q.map((x) => (x.id === item.id ? { ...x, status: 'done', progress: 100, uploadedDoc: doc } : x)));
      loadDocs();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Upload failed';
      setQueue((q) => q.map((x) => (x.id === item.id ? { ...x, status: 'error', error: msg } : x)));
    }
  };

  const uploadAll = async () => {
    const ready = queue.filter((x) => x.status === 'ready');
    if (ready.length === 0) {
      setGlobalError('Add at least one valid document to upload.');
      return;
    }
    setGlobalError('');
    for (const item of ready) {
      await uploadSingle(item);
    }
  };

  const handleDeleteDoc = async () => {
    if (!deleteTarget) return;
    try {
      await api.del(`/api/documents/${deleteTarget.id}`);
      setDeleteTarget(null);
      loadDocs();
    } catch (e: unknown) {
      setGlobalError(e instanceof Error ? e.message : 'Delete failed');
      setDeleteTarget(null);
    }
  };

  const fmtSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[24px] font-semibold text-[#17365D]">Upload Document</h1>
        <p className="text-sm text-[#667085]">
          Upload any official document directly — no sign-in required. Text, tables, images, logos, signatures, and
          stamps are preserved automatically, languages are detected, and proofreading runs immediately.
        </p>
      </div>

      {globalError && (
        <div className="p-3 rounded border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-sm flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{globalError}</span>
        </div>
      )}

      {/* Language selector */}
      <div className="gov-card p-4 max-w-md">
        <LanguageSelect
          label="Document Language (Optional — Auto-detect works for 66+ languages)"
          value={sourceLang}
          onChange={setSourceLang}
          includeAuto
          showCapabilities={false}
        />
      </div>

      {/* Dropzone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragActive(true); }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          if (e.dataTransfer.files?.length) validateAndAdd(e.dataTransfer.files);
        }}
        className={`gov-card border-2 border-dashed p-10 text-center transition-colors ${
          dragActive ? 'border-[#17365D] bg-[#EFF4FF]' : 'border-[#CBD2D9] bg-white'
        }`}
      >
        <Upload className="w-8 h-8 mx-auto text-[#315B85] mb-3" />
        <p className="text-[16px] font-medium text-[#17365D]">
          Drag and drop documents here to upload &amp; proofread
        </p>
        <p className="text-xs text-[#667085] mt-1 mb-4">
          Supported: PDF (digital &amp; scanned), DOCX, DOC, TXT, PPTX, XLSX, JPG, PNG, RTF, ODT — Max {MAX_MB} MB per file
        </p>
        <button type="button" onClick={() => inputRef.current?.click()} className="btn-primary">
          Browse Files
        </button>
        <input
          ref={inputRef}
          type="file"
          multiple
          className="hidden"
          accept={ALLOWED_EXTS.join(',')}
          onChange={(e) => {
            if (e.target.files?.length) validateAndAdd(e.target.files);
            e.target.value = '';
          }}
        />
        <input
          ref={replaceInputRef}
          type="file"
          className="hidden"
          accept={ALLOWED_EXTS.join(',')}
          onChange={(e) => {
            if (e.target.files?.[0]) handleReplace(e.target.files[0]);
            e.target.value = '';
          }}
        />
      </div>

      {/* Upload Queue */}
      {queue.length > 0 && (
        <div className="gov-card overflow-hidden">
          <div className="px-4 py-3 border-b border-[#E1E5EA] flex items-center justify-between">
            <h2 className="text-[16px] font-semibold text-[#17365D]">Selected Files ({queue.length})</h2>
            <div className="flex gap-2">
              <button type="button" className="btn-secondary text-xs py-1.5" onClick={() => setQueue([])}>
                Clear
              </button>
              <button
                type="button"
                className="btn-primary text-xs py-1.5"
                onClick={uploadAll}
                disabled={!queue.some((x) => x.status === 'ready')}
              >
                <Upload className="w-3.5 h-3.5" />
                Upload &amp; Proofread
              </button>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="gov-table">
              <thead>
                <tr>
                  <th>File / Title</th>
                  <th>Size</th>
                  <th>Progress</th>
                  <th>Status</th>
                  <th>Next Actions</th>
                </tr>
              </thead>
              <tbody>
                {queue.map((item) => (
                  <tr key={item.id}>
                    <td className="min-w-[200px]">
                      <div className="flex items-center gap-2">
                        <FileText className="w-4 h-4 text-[#315B85] shrink-0" />
                        <div className="flex-1 min-w-0">
                          {item.status === 'ready' ? (
                            <input
                              className="gov-input py-1 text-sm"
                              value={item.title}
                              onChange={(e) =>
                                setQueue((q) => q.map((x) => (x.id === item.id ? { ...x, title: e.target.value } : x)))
                              }
                            />
                          ) : (
                            <div className="font-medium truncate">{item.title}</div>
                          )}
                          <div className="text-[11px] text-[#667085] truncate">{item.file.name}</div>
                        </div>
                      </div>
                    </td>
                    <td className="text-xs whitespace-nowrap">{fmtSize(item.file.size)}</td>
                    <td className="w-32">
                      <div className="w-full bg-[#E1E5EA] h-2 rounded overflow-hidden">
                        <div
                          className={`h-2 transition-all ${item.status === 'done' ? 'bg-[#218653]' : item.status === 'error' ? 'bg-[#D64545]' : 'bg-[#17365D]'}`}
                          style={{ width: `${item.progress}%` }}
                        />
                      </div>
                    </td>
                    <td className="text-xs">
                      {item.status === 'ready' && <span className="text-[#315B85] font-medium">Ready</span>}
                      {item.status === 'uploading' && <span className="text-[#17365D] font-medium">Processing...</span>}
                      {item.status === 'done' && item.uploadedDoc && (
                        <span className="text-[#218653] font-medium inline-flex items-center gap-1">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Ready ({item.uploadedDoc.error_count} issues found)
                        </span>
                      )}
                      {item.status === 'error' && <span className="text-[#D64545]">{item.error}</span>}
                    </td>
                    <td>
                      {item.status === 'done' && item.uploadedDoc ? (
                        <div className="flex flex-wrap gap-1.5">
                          <Link to={`/review/${item.uploadedDoc.id}`} className="btn-primary text-xs py-1 px-2.5">
                            Error Review
                          </Link>
                          <Link to={`/translation/${item.uploadedDoc.id}`} className="btn-secondary text-xs py-1 px-2.5">
                            <Languages className="w-3.5 h-3.5" /> Translate
                          </Link>
                          <button
                            type="button"
                            className="btn-secondary text-xs py-1 px-2.5"
                            onClick={() => api.downloadFile(`/api/documents/${item.uploadedDoc!.id}/outputs/corrected/download?output_format=original`, `${item.uploadedDoc!.title}_corrected`)}
                          >
                            <FileCheck2 className="w-3.5 h-3.5" /> Corrected Doc
                          </button>
                          <button
                            type="button"
                            className="btn-secondary text-xs py-1 px-2.5"
                            onClick={() => api.downloadFile(`/api/documents/${item.uploadedDoc!.id}/outputs/errors-report/download`, `${item.uploadedDoc!.title}_errors_report.pdf`)}
                          >
                            <FileSpreadsheet className="w-3.5 h-3.5" /> Report PDF
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            title="Replace file"
                            className="p-1.5 rounded border border-[#CBD2D9] hover:bg-[#F5F6F8]"
                            onClick={() => {
                              replaceTargetId.current = item.id;
                              replaceInputRef.current?.click();
                            }}
                            disabled={item.status === 'uploading'}
                          >
                            <RefreshCw className="w-3.5 h-3.5 text-[#315B85]" />
                          </button>
                          <button
                            type="button"
                            title="Remove file"
                            className="p-1.5 rounded border border-[#FECDCA] hover:bg-[#FEF3F2]"
                            onClick={() => setQueue((q) => q.filter((x) => x.id !== item.id))}
                            disabled={item.status === 'uploading'}
                          >
                            <Trash2 className="w-3.5 h-3.5 text-[#D64545]" />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Uploaded Documents List */}
      <div className="gov-card overflow-hidden">
        <div className="px-4 py-3 border-b border-[#E1E5EA]">
          <h2 className="text-[16px] font-semibold text-[#17365D]">
            Uploaded Documents ({recentDocs.length})
          </h2>
        </div>
        {recentDocs.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#667085]">
            No documents uploaded yet. Upload a file above to start proofreading, translating, or downloading reports.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="gov-table">
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Language</th>
                  <th>Errors</th>
                  <th>Uploaded</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {recentDocs.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <div className="font-medium text-[#17365D]">{d.title}</div>
                      <div className="text-[11px] text-[#667085]">
                        {d.original_filename} • {fmtSize(d.file_size)} • {d.page_count} page(s)
                      </div>
                    </td>
                    <td className="text-xs uppercase font-medium">{d.source_language || 'Auto'}</td>
                    <td className="text-xs whitespace-nowrap">
                      {d.resolved_error_count}/{d.error_count} resolved
                    </td>
                    <td className="text-xs text-[#667085] whitespace-nowrap">
                      {new Date(d.created_at).toLocaleString()}
                    </td>
                    <td>
                      <div className="flex flex-wrap items-center gap-1.5 text-xs">
                        <Link to={`/review/${d.id}`} className="btn-secondary py-1 px-2 text-xs">
                          Error Review
                        </Link>
                        <Link to={`/translation/${d.id}`} className="btn-secondary py-1 px-2 text-xs">
                          Translate
                        </Link>
                        <Link to={`/corrected/${d.id}`} className="btn-secondary py-1 px-2 text-xs">
                          <Download className="w-3 h-3" /> Corrected Doc
                        </Link>
                        <Link to={`/report/${d.id}`} className="btn-secondary py-1 px-2 text-xs">
                          <FileSpreadsheet className="w-3 h-3" /> Report PDF
                        </Link>
                        <button
                          type="button"
                          title="Delete document"
                          className="p-1.5 rounded border border-[#FECDCA] hover:bg-[#FEF3F2]"
                          onClick={() => setDeleteTarget(d)}
                        >
                          <Trash2 className="w-3.5 h-3.5 text-[#D64545]" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmModal
        open={!!deleteTarget}
        title="Delete Document"
        message={`Delete "${deleteTarget?.title}" and its generated outputs permanently?`}
        confirmLabel="Delete"
        danger
        onConfirm={handleDeleteDoc}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
