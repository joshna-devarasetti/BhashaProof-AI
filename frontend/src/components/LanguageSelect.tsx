import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, Search, X } from 'lucide-react';
import { api } from '../api/client';
import type { LanguageInfo } from '../types';
import { StatusBadge } from './StatusBadge';

interface Props {
  value: string;
  onChange: (code: string) => void;
  includeAuto?: boolean;
  label?: string;
  showCapabilities?: boolean;
  placeholder?: string;
  capabilityHint?: 'proofreading' | 'ocr' | 'translation';
  endpoint?: string;
  onProviderMeta?: (meta: { provider_label: string; total: number }) => void;
}

// Module-level cache so multiple dropdowns don't re-fetch unnecessarily
const _langCache: Record<string, { languages: LanguageInfo[]; provider_label: string; total: number }> = {};

export const LanguageSelect: React.FC<Props> = ({
  value,
  onChange,
  includeAuto = false,
  label,
  showCapabilities = false,
  placeholder = 'Select language...',
  capabilityHint = 'translation',
  endpoint = '/api/translation/languages',
  onProviderMeta,
}) => {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [langs, setLangs] = useState<LanguageInfo[]>(_langCache[endpoint]?.languages || []);
  const [loading, setLoading] = useState(!_langCache[endpoint]);
  const [loadErr, setLoadErr] = useState('');
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (_langCache[endpoint]) {
      setLangs(_langCache[endpoint].languages);
      setLoading(false);
      onProviderMeta?.({
        provider_label: _langCache[endpoint].provider_label,
        total: _langCache[endpoint].total,
      });
      return;
    }
    setLoading(true);
    setLoadErr('');
    api
      .get<{ languages: LanguageInfo[]; provider_label?: string; total: number }>(endpoint)
      .then((d) => {
        const list = d.languages || [];
        const meta = {
          languages: list,
          provider_label: d.provider_label || 'Translation Provider',
          total: d.total || list.length,
        };
        _langCache[endpoint] = meta;
        setLangs(list);
        onProviderMeta?.({ provider_label: meta.provider_label, total: meta.total });
      })
      .catch((e: unknown) => {
        setLoadErr(e instanceof Error ? e.message : 'Failed to load languages');
      })
      .finally(() => setLoading(false));
  }, [endpoint]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return langs;
    return langs.filter((l) =>
      `${l.code} ${l.name} ${l.native_name} ${l.script} ${l.region}`.toLowerCase().includes(q)
    );
  }, [langs, search]);

  const selected = langs.find((l) => l.code.toLowerCase() === (value || '').toLowerCase());

  return (
    <div className="relative" ref={ref}>
      {label && <label className="block text-[13px] font-medium text-[#252B33] mb-1">{label}</label>}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="gov-input flex items-center justify-between text-left bg-white"
      >
        <span className="truncate">
          {value === 'auto' && includeAuto
            ? 'Auto Detect Language'
            : selected
            ? selected.native_name && selected.native_name !== selected.name
              ? `${selected.name} (${selected.native_name})`
              : `${selected.name} (${selected.code})`
            : loading
            ? 'Loading languages...'
            : placeholder}
        </span>
        <ChevronDown className="w-4 h-4 text-[#667085] shrink-0 ml-2" />
      </button>

      {open && (
        <div className="absolute z-40 mt-1 w-full min-w-[290px] bg-white border border-[#CBD2D9] rounded-[6px] shadow-md max-h-80 flex flex-col">
          <div className="p-2 border-b border-[#E1E5EA] flex items-center gap-2">
            <Search className="w-4 h-4 text-[#667085] shrink-0" />
            <input
              type="text"
              autoFocus
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={`Search ${langs.length} languages by name or code...`}
              className="w-full text-sm focus:outline-none"
            />
            {search && (
              <button type="button" onClick={() => setSearch('')} className="text-[#667085] hover:text-[#252B33]">
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          <div className="overflow-y-auto divide-y divide-[#F2F4F7]">
            {includeAuto && (
              <button
                type="button"
                onClick={() => {
                  onChange('auto');
                  setOpen(false);
                }}
                className={`w-full text-left px-3 py-2 text-sm hover:bg-[#F5F6F8] ${value === 'auto' ? 'bg-[#EFF4FF] font-medium text-[#17365D]' : ''}`}
              >
                Auto Detect Language (Recommended)
              </button>
            )}
            {loadErr ? (
              <div className="p-3 text-xs text-[#D64545] text-center">{loadErr}</div>
            ) : loading ? (
              <div className="p-3 text-xs text-[#667085] text-center">Loading supported languages...</div>
            ) : filtered.length === 0 ? (
              <div className="p-3 text-xs text-[#667085] text-center">No matching language found.</div>
            ) : (
              filtered.map((lang) => (
                <button
                  key={lang.code}
                  type="button"
                  onClick={() => {
                    onChange(lang.code);
                    setOpen(false);
                  }}
                  className={`w-full text-left px-3 py-2 hover:bg-[#F5F6F8] flex items-center justify-between gap-2 ${value === lang.code ? 'bg-[#EFF4FF]' : ''}`}
                >
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-[#252B33] truncate">
                      {lang.name}{' '}
                      {lang.native_name && lang.native_name !== lang.name && (
                        <span className="font-normal text-[#667085] doc-script-text">{lang.native_name}</span>
                      )}
                    </div>
                    <div className="text-[11px] text-[#667085] truncate">
                      Code: {lang.code}
                    </div>
                  </div>
                  {showCapabilities && (
                    <StatusBadge value={lang[capabilityHint].status} />
                  )}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
