import type { CSSProperties, ReactNode, SelectHTMLAttributes } from "react";

/** Opens and closes its children with height motion. They stay mounted; CSS hides them from focus while closed. */
export function Collapse({ open, children }: { open: boolean; children: ReactNode }) {
  return <div className={open ? "dl-collapse is-open" : "dl-collapse"}><div className="dl-collapse__body">{children}</div></div>;
}

/** Filter segments with a thumb that slides to the chosen one. */
export function FilterTabs<Value extends string>({ label, items, value, onChange }: {
  label: string;
  items: readonly { value: Value; label: string; count?: number }[];
  value: Value;
  onChange: (value: Value) => void;
}) {
  const style = { "--n": items.length, "--i": Math.max(0, items.findIndex(item => item.value === value)) } as CSSProperties;
  return <div className="mode-tabs dl-filter" role="tablist" aria-label={label} style={style}>
    {items.map(item => <button key={item.value} type="button" role="tab" aria-selected={value === item.value}
      className={value === item.value ? "choice active" : "choice"} onClick={() => onChange(item.value)}>
      {item.count === undefined ? item.label : `${item.label} · ${item.count}`}
    </button>)}
  </div>;
}

export function SelectField({ id, label, inset = false, className = "", children, ...props }: SelectHTMLAttributes<HTMLSelectElement> & {
  id: string;
  label: ReactNode;
  inset?: boolean;
}) {
  return <label className="dl-field" htmlFor={id}><span>{label}</span>
    <select {...props} id={id} className={`dl-select${inset ? " dl-select--inset" : ""}${className ? ` ${className}` : ""}`}>{children}</select>
  </label>;
}

export function SegmentedControl<Value extends string>({ label, items, value, onChange, idPrefix, panelId }: {
  label: string;
  items: readonly { value: Value; label: ReactNode; icon?: ReactNode }[];
  value: Value;
  onChange: (value: Value) => void;
  idPrefix: string;
  panelId: (value: Value) => string;
}) {
  return <div className="mode-tabs dl-segmented" role="tablist" aria-label={label}>
    {items.map(item => <button key={item.value} type="button" role="tab" id={`${idPrefix}-${item.value}`}
      aria-selected={value === item.value} aria-controls={panelId(item.value)}
      className={value === item.value ? "mode-tab active" : "mode-tab"} onClick={() => onChange(item.value)}>
      {item.icon}<span>{item.label}</span>
    </button>)}
  </div>;
}
