import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeftRight,
  Check,
  Copy,
  Download,
  Languages,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import { DocumentPicker } from '../components/DocumentPicker';
import { LanguageSelect } from '../components/LanguageSelect';
import { StatusBadge } from '../components/StatusBadge';
import type { TranslationRecord } from '../types';

export const TranslationPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const [tab, setTab] = useState<'document' | 'text'>(id ? 'document' : 'document');
  const [providerMeta, setProviderMeta] = useState<{ provider_label: string; total: number } | null>(null);

  // --- Document Translation state ---
  const [docId, setDocId] = useState<number | null>(id ? Number(id) : null);
  const [sourceLang, setSourceLang] = useState('auto');
  const [detectedDocLang, setDetectedDocLang] = useState<{ code: string; name: string; confidence?: number } | null>(null);
  const [detectingDoc, setDetectingDoc] = useState(false);
  const [targetLang, setTargetLang] = useState('te');
  const [useCorrected, setUseCorrected] = useState(true);
  const [downloadFmt, setDownloadFmt] = useState<'docx' | 'pdf' | 'txt'>('docx');
  const [translations, setTranslations] = useState<TranslationRecord[]>([]);
  const [activeTrId, setActiveTrId] = useState<number | null>(null);
  const [draftSegments, setDraftSegments] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [copiedDoc, setCopiedDoc] = useState(false);

  // --- Quick Text Translator state ---
  const [freeSourceLang, setFreeSourceLang] = useState('auto');
  const [freeTargetLang, setFreeTargetLang] = useState('ja');
  const [freeInput, setFreeInput] = useState('');
  const [freeOutput, setFreeOutput] = useState('');
  const [freeMeta, setFreeMeta] = useState<{
    engine?: string;
    source_name?: string;
    target_name?: string;
    direction?: 'ltr' | 'rtl';
    font?: string;
    status?: string;
  }>({});
  const [freeLoading, setFreeLoading] = useState(false);
  const [copiedFree, setCopiedFree] = useState(false);

  const [msg, setMsg] = useState('');
  const [warning, setWarning] = useState('');
  const [error, setError] = useState('');

  const clearAlerts = () => {
    setMsg('');
    setWarning('');
    setError('');
  };

  const loadDocTranslations = (targetId: number) => {
    api
      .get<{ translations: TranslationRecord[] }>(`/api/documents/${targetId}/translations`)
      .then((res) => {
        setTranslations(res.translations);
        if (res.translations.length > 0 && !res.translations.some((t) => t.id === activeTrId)) {
          setActiveTrId(res.translations[0].id);
        }
      })
      .catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (id) {
      setDocId(Number(id));
      setTab('document');
    }
  }, [id]);

  useEffect(() => {
    if (docId) {
      setDetectedDocLang(null);
      loadDocTranslations(docId);
    }
  }, [docId]);

  const activeTr = translations.find((t) => t.id === activeTrId) || null;

  useEffect(() => {
    if (activeTr) {
      const m: Record<string, string> = {};
      activeTr.segments.forEach((s) => {
        m[s.block_id] = s.translated_text || '';
      });
      setDraftSegments(m);
    }
  }, [activeTrId, translations.length]);

  const handleDetectDocument = async () => {
    if (!docId) return;
    setDetectingDoc(true);
    clearAlerts();
    try {
      const res = await api.post<{ code: string; name: string; confidence?: number }>('/api/translation/detect', {
        document_id: docId,
      });
      setDetectedDocLang(res);
      setMsg(`Detected document language: ${res.name} (${res.code}).`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Language detection failed.');
    } finally {
      setDetectingDoc(false);
    }
  };

  const handleTranslateDoc = async (overrideTarget?: string, overrideSource?: string) => {
    if (!docId) {
      setError('Please select or upload a document first.');
      return;
    }
    const tgt = overrideTarget || targetLang;
    const src = overrideSource || sourceLang;
    if (!tgt) {
      setError('Please select a target language.');
      return;
    }
    setRunning(true);
    clearAlerts();
    try {
      const tr = await api.post<TranslationRecord>('/api/translation/document', {
        document_id: docId,
        source_language: src,
        target_language: tgt,
        use_corrected: useCorrected,
        engine_preference: 'auto',
      });
      setTranslations((prev) => [tr, ...prev]);
      setActiveTrId(tr.id);

      // NEVER display success message on failed or partial translation!
      if (tr.status === 'failed') {
        setError(tr.notes?.[0] || 'Translation failed. Please retry.');
      } else if (tr.status === 'partial') {
        setWarning(tr.notes?.join(' ') || 'Some segments could not be translated.');
      } else {
        setMsg(
          `Translation completed: ${tr.source_language_name} → ${tr.target_language_name} (${tr.segments.length} segment(s) via ${tr.engine}).`
        );
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Translation request failed.');
    } finally {
      setRunning(false);
    }
  };

  const saveEdits = async () => {
    if (!docId || !activeTr) return;
    setSaving(true);
    clearAlerts();
    try {
      await api.patch(`/api/documents/${docId}/translations/${activeTr.id}`, {
        segments: activeTr.segments.map((s) => ({
          block_id: s.block_id,
          translated_text: draftSegments[s.block_id] ?? s.translated_text,
        })),
      });
      setMsg('Edited translation saved.');
      loadDocTranslations(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to save translation edits.');
    } finally {
      setSaving(false);
    }
  };

  const copyDocumentTranslation = async () => {
    if (!activeTr) return;
    const text = activeTr.segments
      .map((s) => draftSegments[s.block_id] ?? s.translated_text ?? '')
      .filter((t) => t.trim())
      .join('\n\n');
    await navigator.clipboard.writeText(text);
    setCopiedDoc(true);
    setTimeout(() => setCopiedDoc(false), 1800);
  };

  const deleteTr = async (trId: number) => {
    if (!docId) return;
    try {
      await api.del(`/api/documents/${docId}/translations/${trId}`);
      if (activeTrId === trId) setActiveTrId(null);
      loadDocTranslations(docId);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Delete failed.');
    }
  };

  // --- Quick Text Translator handlers ---
  const runFreeTranslate = async () => {
    if (!freeInput.trim()) {
      setError('Please enter text to translate.');
      return;
    }
    setFreeLoading(true);
    clearAlerts();
    try {
      const res = await api.post<{
        status: string;
        engine: string;
        source_language: string;
        source_language_name: string;
        target_language: string;
        target_language_name: string;
        translated_text: string;
        target_direction: 'ltr' | 'rtl';
        target_font_family: string;
        notes?: string[];
      }>('/api/translation/translate', {
        text: freeInput,
        source_language: freeSourceLang,
        target_language: freeTargetLang,
      });
      setFreeOutput(res.translated_text);
      setFreeMeta({
        engine: res.engine,
        source_name: `${res.source_language_name} (${res.source_language})`,
        target_name: `${res.target_language_name} (${res.target_language})`,
        direction: res.target_direction,
        font: res.target_font_family,
        status: res.status,
      });
      if (res.status === 'failed') {
        setError(res.notes?.[0] || 'Translation failed.');
      } else if (res.status === 'partial') {
        setWarning(res.notes?.join(' ') || 'Translation partially completed.');
      } else {
        setMsg(`Translated from ${res.source_language_name} to ${res.target_language_name}.`);
      }
    } catch (e: unknown) {
      setFreeOutput('');
      setError(e instanceof Error ? e.message : 'Translation failed.');
    } finally {
      setFreeLoading(false);
    }
  };

  const swapFreeLanguages = () => {
    if (freeSourceLang === 'auto') return;
    const prevS = freeSourceLang;
    const prevT = freeTargetLang;
    setFreeSourceLang(prevT);
    setFreeTargetLang(prevS);
    if (freeOutput) {
      setFreeInput(freeOutput);
      setFreeOutput(freeInput);
    }
  };

  const copyFreeOutput = async () => {
    if (!freeOutput) return;
    await navigator.clipboard.writeText(freeOutput);
    setCopiedFree(true);
    setTimeout(() => setCopiedFree(false), 1800);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[24px] font-semibold text-[#17365D]">Multilingual Translation</h1>
          <p className="text-sm text-[#667085]">
            Translate uploaded documents or text between any languages supported by the active translation provider.
          </p>
        </div>
        {providerMeta && (
          <div className="text-xs px-3 py-1.5 rounded border border-[#E1E5EA] bg-white text-[#475467]">
            Provider: <strong className="text-[#17365D]">{providerMeta.provider_label}</strong> •{' '}
            <strong>{providerMeta.total}</strong> languages available
          </div>
        )}
      </div>

      {/* Mode Tabs */}
      <div className="flex border-b border-[#E1E5EA] gap-1">
        <button
          type="button"
          onClick={() => { setTab('document'); clearAlerts(); }}
          className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px ${
            tab === 'document' ? 'border-[#17365D] text-[#17365D]' : 'border-transparent text-[#667085]'
          }`}
        >
          Translate Uploaded Document
        </button>
        <button
          type="button"
          onClick={() => { setTab('text'); clearAlerts(); }}
          className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px ${
            tab === 'text' ? 'border-[#17365D] text-[#17365D]' : 'border-transparent text-[#667085]'
          }`}
        >
          Quick Text Translator
        </button>
      </div>

      {/* Alerts */}
      {error && (
        <div className="p-3 rounded border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-sm flex items-start gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}
      {warning && (
        <div className="p-3 rounded border border-[#FEDF89] bg-[#FFFAEB] text-[#B54708] text-sm flex items-start gap-2">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{warning}</span>
        </div>
      )}
      {msg && (
        <div className="p-3 rounded border border-[#ABEFC6] bg-[#ECFDF3] text-[#218653] text-sm">{msg}</div>
      )}

      {/* TAB 1: Document Translation */}
      {tab === 'document' && (
        <div className="space-y-5">
          <DocumentPicker
            selectedId={docId}
            onSelect={(newId) => {
              setDocId(newId);
              navigate(`/translation/${newId}`, { replace: true });
            }}
          />

          <div className="gov-card p-5 space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-end">
              <div className="md:col-span-5">
                <LanguageSelect
                  label="Source Language"
                  value={sourceLang}
                  onChange={setSourceLang}
                  includeAuto
                  endpoint="/api/translation/languages"
                  onProviderMeta={setProviderMeta}
                />
              </div>
              <div className="md:col-span-5">
                <LanguageSelect
                  label="Target Language"
                  value={targetLang}
                  onChange={setTargetLang}
                  endpoint="/api/translation/languages"
                  onProviderMeta={setProviderMeta}
                />
              </div>
              <div className="md:col-span-2">
                <button
                  type="button"
                  className="btn-secondary w-full text-xs py-2.5"
                  onClick={handleDetectDocument}
                  disabled={!docId || detectingDoc}
                >
                  {detectingDoc ? 'Detecting...' : 'Detect Language'}
                </button>
              </div>
            </div>

            {detectedDocLang && (
              <div className="text-xs text-[#17365D] bg-[#EFF4FF] border border-[#C7D7FE] rounded px-3 py-1.5 inline-block">
                Detected Source Language: <strong>{detectedDocLang.name}</strong> ({detectedDocLang.code})
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1 border-t border-[#E1E5EA]">
              <label className="flex items-center gap-2 text-xs text-[#475467]">
                <input
                  type="checkbox"
                  checked={useCorrected}
                  onChange={(e) => setUseCorrected(e.target.checked)}
                  className="w-4 h-4 accent-[#17365D]"
                />
                Translate proofread/corrected text (tables, headers, footers, lists &amp; paragraphs included; images &amp; seals preserved)
              </label>
              <button
                type="button"
                className="btn-primary px-5"
                onClick={() => handleTranslateDoc()}
                disabled={!docId || running}
              >
                <Languages className="w-4 h-4" />
                {running ? 'Translating Document...' : 'Translate Document'}
              </button>
            </div>
          </div>

          {translations.length > 0 && (
            <div className="gov-card overflow-hidden">
              {/* Saved translation selector & actions */}
              <div className="px-4 py-3 bg-[#F5F6F8] border-b border-[#E1E5EA] flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-1.5">
                  {translations.map((tr) => (
                    <button
                      key={tr.id}
                      type="button"
                      onClick={() => setActiveTrId(tr.id)}
                      className={`px-3 py-1.5 rounded text-xs font-medium border ${
                        tr.id === activeTrId
                          ? 'bg-[#17365D] text-white border-[#17365D]'
                          : 'bg-white text-[#252B33] border-[#CBD2D9]'
                      }`}
                    >
                      {tr.source_language_name} → {tr.target_language_name}
                    </button>
                  ))}
                </div>

                {activeTr && docId && (
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      className="btn-secondary text-xs py-1.5"
                      onClick={() => handleTranslateDoc(activeTr.target_language, activeTr.source_language)}
                      disabled={running}
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${running ? 'animate-spin' : ''}`} />
                      Translate Again
                    </button>
                    <button type="button" className="btn-secondary text-xs py-1.5" onClick={copyDocumentTranslation}>
                      {copiedDoc ? <Check className="w-3.5 h-3.5 text-[#218653]" /> : <Copy className="w-3.5 h-3.5" />}
                      {copiedDoc ? 'Copied' : 'Copy Translation'}
                    </button>
                    <button type="button" className="btn-secondary text-xs py-1.5" onClick={saveEdits} disabled={saving}>
                      <Save className="w-3.5 h-3.5" />
                      {saving ? 'Saving...' : 'Save Edits'}
                    </button>
                    <select
                      className="gov-input w-24 py-1 text-xs"
                      value={downloadFmt}
                      onChange={(e) => setDownloadFmt(e.target.value as typeof downloadFmt)}
                    >
                      <option value="docx">DOCX</option>
                      <option value="pdf">PDF</option>
                      <option value="txt">TXT</option>
                    </select>
                    <button
                      type="button"
                      className="btn-primary text-xs py-1.5"
                      onClick={() =>
                        api.downloadFile(
                          `/api/documents/${docId}/translations/${activeTr.id}/download?fmt=${downloadFmt}`,
                          `translation_${activeTr.target_language}.${downloadFmt}`
                        )
                      }
                    >
                      <Download className="w-3.5 h-3.5" />
                      Download Translated Document
                    </button>
                    <button
                      type="button"
                      className="p-1.5 rounded border border-[#FECDCA] text-[#D64545] hover:bg-[#FEF3F2]"
                      onClick={() => deleteTr(activeTr.id)}
                      title="Delete translation"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>

              {/* Metadata summary strip */}
              {activeTr && (
                <div className="px-4 py-2.5 bg-white border-b border-[#E1E5EA] flex flex-wrap items-center gap-4 text-xs">
                  <span>Original Language: <strong className="text-[#17365D]">{activeTr.source_language_name} ({activeTr.source_language})</strong></span>
                  <span>Target Language: <strong className="text-[#17365D]">{activeTr.target_language_name} ({activeTr.target_language})</strong></span>
                  <span className="flex items-center gap-1.5">Status: <StatusBadge value={activeTr.status} /></span>
                  <span className="text-[#667085]">Provider: {activeTr.engine}</span>
                  <span className="text-[#667085]">Segments: {activeTr.segments.length}</span>
                </div>
              )}

              {/* Side-by-side editable table */}
              {activeTr && (
                <div className="overflow-x-auto max-h-[580px] overflow-y-auto">
                  <table className="gov-table">
                    <thead>
                      <tr>
                        <th className="w-20">Location</th>
                        <th className="w-1/2">Original Content ({activeTr.source_language_name})</th>
                        <th className="w-1/2">Translated Content ({activeTr.target_language_name}) — Editable</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activeTr.segments.map((s) => (
                        <tr key={s.block_id}>
                          <td className="text-xs text-[#667085] whitespace-nowrap">
                            p.{s.page_number}
                            <div className="text-[10px] uppercase">{s.type.replace('_', ' ')}</div>
                          </td>
                          <td className="doc-script-text text-sm whitespace-pre-wrap">{s.source_text}</td>
                          <td>
                            <textarea
                              rows={Math.max(2, Math.min(6, Math.ceil((s.source_text || '').length / 65)))}
                              dir={activeTr.target_direction}
                              style={{ fontFamily: activeTr.target_font_family }}
                              className="gov-input text-sm leading-relaxed"
                              value={draftSegments[s.block_id] ?? s.translated_text}
                              onChange={(e) => setDraftSegments((prev) => ({ ...prev, [s.block_id]: e.target.value }))}
                            />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Quick Text Translator */}
      {tab === 'text' && (
        <div className="gov-card p-5 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-11 gap-3 items-end">
            <div className="md:col-span-5">
              <LanguageSelect
                label="Source Language"
                value={freeSourceLang}
                onChange={setFreeSourceLang}
                includeAuto
                endpoint="/api/translation/languages"
                onProviderMeta={setProviderMeta}
              />
            </div>
            <div className="md:col-span-1 flex justify-center">
              <button
                type="button"
                className="btn-secondary p-2"
                title="Swap languages"
                onClick={swapFreeLanguages}
                disabled={freeSourceLang === 'auto'}
              >
                <ArrowLeftRight className="w-4 h-4" />
              </button>
            </div>
            <div className="md:col-span-5">
              <LanguageSelect
                label="Target Language"
                value={freeTargetLang}
                onChange={setFreeTargetLang}
                endpoint="/api/translation/languages"
                onProviderMeta={setProviderMeta}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-[#667085] mb-1">
                Original Content {freeMeta.source_name ? `• Detected: ${freeMeta.source_name}` : ''}
              </label>
              <textarea
                rows={8}
                className="gov-input doc-script-text text-[15px]"
                placeholder="Type or paste text in any language..."
                value={freeInput}
                onChange={(e) => setFreeInput(e.target.value)}
              />
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className="text-xs font-medium text-[#667085]">
                  Translated Content {freeMeta.target_name ? `• ${freeMeta.target_name}` : ''}
                </label>
                {freeOutput && (
                  <button type="button" onClick={copyFreeOutput} className="text-xs text-[#315B85] hover:underline flex items-center gap-1">
                    {copiedFree ? <Check className="w-3.5 h-3.5 text-[#218653]" /> : <Copy className="w-3.5 h-3.5" />}
                    {copiedFree ? 'Copied' : 'Copy Translation'}
                  </button>
                )}
              </div>
              <textarea
                rows={8}
                dir={freeMeta.direction || 'ltr'}
                style={{ fontFamily: freeMeta.font }}
                className="gov-input doc-script-text text-[15px] bg-[#F9FAFB]"
                placeholder="Translated text will appear here..."
                value={freeOutput}
                onChange={(e) => setFreeOutput(e.target.value)}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            {freeMeta.engine && (
              <span className="text-xs text-[#667085]">
                Status: <strong className="text-[#218653] capitalize">{freeMeta.status}</strong> • Provider: <strong>{freeMeta.engine}</strong>
              </span>
            )}
            <div className="flex gap-2 ml-auto">
              {freeOutput && (
                <button type="button" className="btn-secondary" onClick={runFreeTranslate} disabled={freeLoading}>
                  <RefreshCw className={`w-4 h-4 ${freeLoading ? 'animate-spin' : ''}`} />
                  Translate Again
                </button>
              )}
              <button type="button" className="btn-primary px-6" onClick={runFreeTranslate} disabled={freeLoading || !freeInput.trim()}>
                <Languages className="w-4 h-4" />
                {freeLoading ? 'Translating...' : 'Translate'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
