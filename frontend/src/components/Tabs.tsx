import { useId, useState, type KeyboardEvent, type ReactNode } from 'react';

export interface TabItem {
  id: string;
  label: string;
  content: ReactNode;
}

interface Props {
  tabs: TabItem[];
  /** controlled mode; omit for an uncontrolled tab strip that starts on the first tab */
  value?: string;
  onChange?: (id: string) => void;
  label?: string;
}

export function Tabs({ tabs, value, onChange, label }: Props) {
  const base = useId();
  const [inner, setInner] = useState(tabs[0]?.id ?? '');
  const current = value ?? inner;
  const select = (id: string) => {
    setInner(id);
    onChange?.(id);
    document.getElementById(`${base}-tab-${id}`)?.focus();
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex((t) => t.id === current);
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (e.key === 'Home' || e.key === 'End' || step) {
      e.preventDefault();
      const next =
        e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (index + step + tabs.length) % tabs.length;
      const target = tabs[next];
      if (target) select(target.id);
    }
  };
  const active = tabs.find((t) => t.id === current);
  return (
    <div className="tabs">
      <div className="tablist no-print" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
        {tabs.map((t) => (
          <button
            key={t.id}
            id={`${base}-tab-${t.id}`}
            type="button"
            role="tab"
            aria-selected={t.id === current}
            aria-controls={`${base}-panel`}
            tabIndex={t.id === current ? 0 : -1}
            className="tab"
            onClick={() => select(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div id={`${base}-panel`} role="tabpanel" aria-labelledby={`${base}-tab-${current}`}>
        {active?.content}
      </div>
    </div>
  );
}
