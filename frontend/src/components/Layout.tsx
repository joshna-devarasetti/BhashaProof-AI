import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  CheckSquare,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  Languages,
  Menu,
  Upload,
  X,
} from 'lucide-react';

const NAV_ITEMS = [
  { to: '/', label: 'Upload Document', icon: Upload, end: true },
  { to: '/review', label: 'Error Review', icon: CheckSquare },
  { to: '/translation', label: 'Translation', icon: Languages },
  { to: '/corrected', label: 'Corrected Document', icon: FileCheck2 },
  { to: '/report', label: 'Errors Report (PDF)', icon: FileSpreadsheet },
];

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const sidebarContent = (
    <div className="flex flex-col h-full bg-[#17365D] text-white w-64 select-none">
      {/* Brand header */}
      <div className="px-4 py-4 border-b border-white/15 flex items-center justify-between">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded bg-white text-[#17365D] flex items-center justify-center shrink-0">
            <FileText className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <div className="text-[15px] font-semibold tracking-tight leading-tight truncate">
              BhashaProof AI
            </div>
            <div className="text-[11px] text-white/70 truncate">
              Multilingual Proofreading
            </div>
          </div>
        </div>
        <button
          className="lg:hidden text-white/80 hover:text-white"
          onClick={() => setSidebarOpen(false)}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* ONLY the 5 core navigation items */}
      <nav className="flex-1 overflow-y-auto px-2.5 py-4 space-y-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-[5px] text-[14px] transition-colors ${
                  isActive
                    ? 'bg-[#315B85] text-white font-medium'
                    : 'text-white/85 hover:bg-white/10 hover:text-white'
                }`
              }
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="px-4 py-3 border-t border-white/15 bg-[#122a49] text-[11px] text-white/70">
        Accurate Documents. Every Language. Every Time.
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#F5F6F8]">
      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:block fixed inset-y-0 left-0 z-30 w-64">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div className="fixed inset-0 bg-black/40" onClick={() => setSidebarOpen(false)} />
          <div className="relative z-50">{sidebarContent}</div>
        </div>
      )}

      {/* Main content */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        <header className="h-14 bg-white border-b border-[#E1E5EA] px-4 lg:px-6 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden p-1.5 rounded border border-[#E1E5EA] text-[#17365D]"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="text-sm font-medium text-[#17365D] truncate">
              BhashaProof AI — Multilingual Document Proofreading &amp; Translation
            </span>
          </div>
          <span className="hidden sm:inline-block text-xs text-[#667085]">
            130+ Languages Supported
          </span>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1400px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
};
