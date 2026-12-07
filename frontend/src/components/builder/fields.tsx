"use client";

import { useState } from "react";

import { useAt, useFieldId, useProblems } from "@/components/builder/context";
import { NativeSelect } from "@/components/native-select";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Path } from "@/lib/spec/path";
import { cn } from "@/lib/utils";

/** Server problems reported at exactly `path`, shown under the control. */
export function FieldProblems({ path, className }: { path: Path; className?: string }) {
  const problems = useProblems(path);
  if (!problems.length) return null;
  return (
    <ul className={cn("text-destructive flex flex-col gap-0.5 text-xs", className)} role="alert">
      {problems.map((p, i) => (
        <li key={i}>{p.message}</li>
      ))}
    </ul>
  );
}

function Field({
  path,
  label,
  hint,
  className,
  children,
  inline,
}: {
  path: Path;
  label: string;
  hint?: string;
  className?: string;
  children: React.ReactNode;
  inline?: boolean;
}) {
  const id = useFieldId(path);
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)} data-path={JSON.stringify(path)}>
      <Label htmlFor={id} className={cn(inline && "sr-only")}>
        {label}
      </Label>
      {children}
      {hint && <p className="text-muted-foreground text-xs">{hint}</p>}
      <FieldProblems path={path} />
    </div>
  );
}

/**
 * A number in the spec. A valid number is written as a number; anything else is written as
 * typed, so the server reports it at this field. Empty removes the key when `optional`.
 */
export function NumberField({
  path,
  label,
  hint,
  optional,
  step,
  unit,
  className,
  inline,
  placeholder,
  prefix,
}: {
  path: Path;
  label: string;
  hint?: string;
  optional?: boolean;
  step?: number | "any";
  unit?: string;
  className?: string;
  inline?: boolean;
  placeholder?: string;
  /** A short visible label before the input (with `inline`, the full label is for screen readers). */
  prefix?: string;
}) {
  const id = useFieldId(path);
  const [value, set] = useAt(path);
  const problems = useProblems(path);
  const shown = value === undefined || value === null ? "" : String(value);
  // Keep what the user typed ("1." or "") while it means the same as the stored value.
  const [draft, setDraft] = useState(shown);
  const text = draft === shown || Number(draft) === value ? draft : shown;
  return (
    <Field path={path} label={label} hint={hint} className={className} inline={inline}>
      <div className="flex items-center gap-1.5">
        {prefix && <span className="text-muted-foreground shrink-0 text-xs">{prefix}</span>}
        <Input
          id={id}
          data-field={JSON.stringify(path)}
          inputMode="decimal"
          value={text}
          step={step}
          placeholder={placeholder ?? (optional ? "—" : undefined)}
          aria-invalid={problems.length > 0 || undefined}
          className="tabular w-full min-w-16"
          onChange={(e) => {
            const raw = e.target.value;
            setDraft(raw);
            const trimmed = raw.trim();
            if (trimmed === "") set(optional ? undefined : "");
            else if (Number.isFinite(Number(trimmed))) set(Number(trimmed));
            else set(raw);
          }}
        />
        {unit && <span className="text-muted-foreground shrink-0 text-xs">{unit}</span>}
      </div>
    </Field>
  );
}

export function TextField({
  path,
  label,
  hint,
  optional,
  type = "text",
  className,
  placeholder,
  transform,
}: {
  path: Path;
  label: string;
  hint?: string;
  optional?: boolean;
  type?: "text" | "date" | "time";
  className?: string;
  placeholder?: string;
  transform?: (s: string) => string;
}) {
  const id = useFieldId(path);
  const [value, set] = useAt(path);
  const problems = useProblems(path);
  return (
    <Field path={path} label={label} hint={hint} className={className}>
      <Input
        id={id}
        data-field={JSON.stringify(path)}
        type={type}
        value={typeof value === "string" ? value : value === undefined ? "" : String(value)}
        placeholder={placeholder}
        aria-invalid={problems.length > 0 || undefined}
        onChange={(e) => {
          const v = transform ? transform(e.target.value) : e.target.value;
          set(v === "" && optional ? undefined : v);
        }}
      />
    </Field>
  );
}

export function SelectField({
  path,
  label,
  options,
  hint,
  className,
  inline,
  onSelect,
}: {
  path: Path;
  label: string;
  options: readonly (readonly [string, string])[];
  hint?: string;
  className?: string;
  inline?: boolean;
  /** Replace the default write (the selected string at `path`). */
  onSelect?: (value: string) => void;
}) {
  const id = useFieldId(path);
  const [value, set] = useAt(path);
  const problems = useProblems(path);
  const current = value === undefined ? "" : String(value);
  const known = options.some(([v]) => v === current);
  return (
    <Field path={path} label={label} hint={hint} className={className} inline={inline}>
      <NativeSelect
        id={id}
        data-field={JSON.stringify(path)}
        value={current}
        aria-invalid={problems.length > 0 || undefined}
        onChange={(e) => (onSelect ? onSelect(e.target.value) : set(e.target.value))}
      >
        {!known && <option value={current}>{current || "—"}</option>}
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </NativeSelect>
    </Field>
  );
}
