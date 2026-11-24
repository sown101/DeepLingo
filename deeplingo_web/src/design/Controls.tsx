import type { KeyboardEvent, ReactNode, SelectHTMLAttributes } from "react";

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
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const current = items.findIndex(item => item.value === value);
    if (current < 0) return;
    let next = -1;
    if (event.key === "ArrowRight") next = (current + 1) % items.length;
    else if (event.key === "ArrowLeft") next = (current - 1 + items.length) % items.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = items.length - 1;
    if (next < 0) return;
    event.preventDefault();
    onChange(items[next].value);
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  }

  return <div className="mode-tabs dl-segmented" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
    {items.map(item => <button key={item.value} type="button" role="tab" id={`${idPrefix}-${item.value}`}
      aria-selected={value === item.value} aria-controls={panelId(item.value)}
      tabIndex={value === item.value ? 0 : -1}
      className={value === item.value ? "mode-tab active" : "mode-tab"} onClick={() => onChange(item.value)}>
      {item.icon}<span>{item.label}</span>
    </button>)}
  </div>;
}
