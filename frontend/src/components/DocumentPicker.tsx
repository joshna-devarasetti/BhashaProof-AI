import React, { useEffect, useState } from 'react';
import { FileText } from 'lucide-react';
import { api } from '../api/client';
import type { DocumentItem } from '../types';
import { StatusBadge } from './StatusBadge';

interface Props {
  selectedId: number | null;
  onSelect: (id: number) => void;
  heading?: string;
}

export const DocumentPicker: React.FC<Props> = ({ selectedId, onSelect, heading = 'Select Document' }) => {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .get<{ items: DocumentItem[] }>('/api/documents?page_size=100')
      .then((res) => {
        setDocs(res.items);
        if (!selectedId && res.items.length > 0) {
          onSelect(res.items[0].id);
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const current = docs.find((d) => d.id === selectedId);

  return (
    <div className="gov-card p-3.5 mb-5 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-2.5 min-w-0">
        <FileText className="w-4 h-4 text-[#17365D] shrink-0" />
        <label className="text-[13px] font-medium text-[#17365D] whitespace-nowrap">{heading}:</label>
        <select
          className="gov-input max-w-md py-1.5 text-sm"
          value={selectedId || ''}
          onChange={(e) => e.target.value && onSelect(Number(e.target.value))}
          disabled={loading || docs.length === 0}
        >
          {loading ? (
            <option value="">Loading documents...</option>
          ) : docs.length === 0 ? (
            <option value="">No documents uploaded yet</option>
          ) : (
            docs.map((d) => (
              <option key={d.id} value={d.id}>
                #{d.id} — {d.title} ({d.file_extension.toUpperCase().replace('.', '')})
              </option>
            ))
          )}
        </select>
      </div>
      {current && (
        <div className="flex items-center gap-2 text-xs text-[#667085]">
          <span>Lang: <strong className="text-[#252B33] uppercase">{current.source_language || 'Auto'}</strong></span>
          <span>•</span>
          <span>Pages: <strong className="text-[#252B33]">{current.page_count}</strong></span>
          <span>•</span>
          <StatusBadge value={current.status} />
        </div>
      )}
    </div>
  );
};
