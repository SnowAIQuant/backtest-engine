"use client";

import { FieldProblems, NumberField, SelectField } from "@/components/builder/fields";
import { useAt, useBuilder } from "@/components/builder/context";
import { newIndicator, newOperand, OPERAND_TYPES, PRICE_FIELDS } from "@/lib/spec/model";
import { isObject, type JsonObject, type Path } from "@/lib/spec/path";

const FIELD_OPTIONS = PRICE_FIELDS.map((f) => [f, f[0].toUpperCase() + f.slice(1)] as const);

/** One side of a comparison: a price field, an indicator with its params, or a number. */
export function OperandEditor({
  path,
  side,
  label,
}: {
  path: Path;
  side: "left" | "right";
  /** Accessible name prefix for the controls (default "Left" / "Right"). */
  label?: string;
}) {
  const { indicators, update } = useBuilder();
  const [operand] = useAt<JsonObject>(path);
  const o = isObject(operand) ? operand : {};
  const type = typeof o.type === "string" ? o.type : "";
  const name = label ?? (side === "left" ? "Left" : "Right");
  const def = indicators.find((i) => i.name === o.ind);

  return (
    <div
      className="bg-muted/40 flex min-w-0 flex-wrap items-start gap-2 rounded-lg border p-2 [&_select]:max-w-48"
      data-path={JSON.stringify(path)}
    >
      <SelectField
        path={[...path, "type"]}
        label={`${name} operand type`}
        inline
        options={OPERAND_TYPES}
        onSelect={(t) => {
          const next = newOperand(t, indicators);
          // keep "N bars ago" across a type change (numbers have no offset)
          if (t !== "constant" && typeof o.offset === "number") next.offset = o.offset;
          update(path, next);
        }}
      />

      {type === "price" && (
        <SelectField
          path={[...path, "field"]}
          label={`${name} price field`}
          inline
          options={FIELD_OPTIONS}
        />
      )}

      {type === "constant" && (
        <NumberField
          path={[...path, "value"]}
          label={`${name} value`}
          inline
          step="any"
          className="w-28"
        />
      )}

      {type === "indicator" && (
        <>
          <SelectField
            path={[...path, "ind"]}
            label={`${name} indicator`}
            inline
            options={indicators.map((i) => [i.name, i.name] as const)}
            onSelect={(name) => {
              const d = indicators.find((i) => i.name === name);
              if (d) update(path, newIndicator(d, o));
            }}
          />
          {/* the registry's params, plus any unknown ones in the spec so they can be fixed */}
          {[
            ...Object.keys(def?.params ?? {}),
            ...Object.keys(isObject(o.params) ? o.params : {}).filter((k) => !def?.params[k]),
          ].map((p) => (
            <NumberField
              key={p}
              path={[...path, "params", p]}
              label={`${name} ${def?.name ?? "indicator"} ${p.replace("_", " ")}`}
              prefix={p.replace("_", " ")}
              inline
              className="w-32"
              step={def?.params[p]?.type === "int" ? 1 : "any"}
            />
          ))}
          {(def?.uses_source || o.source !== undefined) && (
            <SelectField
              path={[...path, "source"]}
              label={`${name} source`}
              inline
              options={FIELD_OPTIONS.map(([v, l]) => [v, `of ${l}`] as const)}
            />
          )}
          {((def?.outputs.length ?? 0) > 0 || o.output !== undefined) && (
            <SelectField
              path={[...path, "output"]}
              label={`${name} output`}
              inline
              options={(def?.outputs ?? []).map((v) => [v, v.replace("_", " ")] as const)}
            />
          )}
          <FieldProblems path={[...path, "params"]} className="basis-full" />
        </>
      )}

      {(type === "price" || type === "indicator") && (
        <NumberField
          path={[...path, "offset"]}
          label={`${name} bars ago`}
          optional
          step={1}
          unit="bars ago"
          placeholder="0"
          className="w-36"
          inline
        />
      )}
      <FieldProblems path={path} className="basis-full" />
    </div>
  );
}
