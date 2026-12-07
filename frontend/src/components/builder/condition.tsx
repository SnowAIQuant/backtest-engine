"use client";

import {
  ArrowDown,
  ArrowUp,
  Copy,
  FolderPlus,
  Plus,
  SquareSlash,
  Trash2,
  Ungroup,
} from "lucide-react";

import { FieldProblems, SelectField } from "@/components/builder/fields";
import { useAt, useBuilder } from "@/components/builder/context";
import { OperandEditor } from "@/components/builder/operand";
import { Button } from "@/components/ui/button";
import { MAX_UI_DEPTH, newCompare, newGroup, OPS } from "@/lib/spec/model";
import { getIn, insertIn, isObject, moveIn, type Json, type Path, setIn } from "@/lib/spec/path";
import { cn } from "@/lib/utils";

const isGroup = (c: unknown) => isObject(c) && (c.type === "all" || c.type === "any");

/** One condition node: a comparison row, an AND/OR group, or a NOT around either. */
export function ConditionNode({ path, depth }: { path: Path; depth: number }) {
  const [node] = useAt(path);
  if (!isObject(node)) return <Unknown path={path} />;
  if (node.type === "compare") return <CompareRow path={path} />;
  if (isGroup(node)) return <Group path={path} depth={depth + 1} />;
  if (node.type === "not") {
    return (
      <div
        className="flex flex-col gap-2 rounded-lg border border-dashed p-2"
        data-path={JSON.stringify(path)}
      >
        <span className="text-muted-foreground text-xs font-semibold tracking-wide">NOT</span>
        <ConditionNode path={[...path, "condition"]} depth={depth} />
        <FieldProblems path={path} />
      </div>
    );
  }
  return <Unknown path={path} />;
}

function Unknown({ path }: { path: Path }) {
  const { update, indicators } = useBuilder();
  const [node] = useAt(path);
  return (
    <div
      className="flex flex-col gap-2 rounded-lg border p-2 text-xs"
      data-path={JSON.stringify(path)}
    >
      <pre className="overflow-auto">{JSON.stringify(node, null, 2) ?? "(empty)"}</pre>
      <FieldProblems path={path} />
      <Button
        variant="outline"
        size="xs"
        className="self-start"
        onClick={() => update(path, newCompare(indicators))}
      >
        Replace with a comparison
      </Button>
    </div>
  );
}

function CompareRow({ path }: { path: Path }) {
  // Container query: three columns only when the row itself is wide, else one per line.
  return (
    <div className="@container flex flex-col gap-1" data-path={JSON.stringify(path)}>
      <div className="grid items-start gap-2 @4xl:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
        <OperandEditor path={[...path, "left"]} side="left" />
        <SelectField
          path={[...path, "op"]}
          label="Comparison"
          inline
          options={OPS}
          className="w-44 @4xl:pt-2"
        />
        <OperandEditor path={[...path, "right"]} side="right" />
      </div>
      <FieldProblems path={path} />
    </div>
  );
}

function Group({ path, depth }: { path: Path; depth: number }) {
  const { edit, update, indicators } = useBuilder();
  const [node] = useAt<{ type: string; conditions?: Json[] }>(path);
  const children = Array.isArray(node?.conditions) ? node.conditions : [];
  const listPath = [...path, "conditions"];
  const joiner = node?.type === "any" ? "OR" : "AND";
  const canNest = depth < MAX_UI_DEPTH;

  return (
    <div
      className={cn("flex flex-col gap-2 rounded-xl border p-3", depth > 1 && "bg-muted/20")}
      data-path={JSON.stringify(path)}
    >
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="radiogroup"
          aria-label="Combine with"
          className="bg-muted inline-flex rounded-lg p-0.5"
        >
          {(["all", "any"] as const).map((t) => (
            <button
              key={t}
              type="button"
              role="radio"
              aria-checked={node?.type === t}
              onClick={() => update([...path, "type"], t)}
              className={cn(
                "rounded-md px-2.5 py-1 text-xs font-medium",
                node?.type === t ? "bg-background shadow-sm" : "text-muted-foreground",
              )}
            >
              {t === "all" ? "ALL (AND)" : "ANY (OR)"}
            </button>
          ))}
        </div>
        <span className="text-muted-foreground text-xs">
          {node?.type === "any" ? "at least one is true" : "every condition is true"}
        </span>
        <div className="ml-auto flex gap-1">
          <Button
            variant="outline"
            size="xs"
            onClick={() =>
              edit((s) => insertIn(s, listPath, children.length, newCompare(indicators)))
            }
          >
            <Plus aria-hidden /> Condition
          </Button>
          <Button
            variant="outline"
            size="xs"
            disabled={!canNest}
            title={canNest ? undefined : `Groups nest at most ${MAX_UI_DEPTH} deep here`}
            onClick={() =>
              edit((s) =>
                insertIn(
                  s,
                  listPath,
                  children.length,
                  newGroup(node?.type === "all" ? "any" : "all", newCompare(indicators)),
                ),
              )
            }
          >
            <FolderPlus aria-hidden /> Group
          </Button>
        </div>
      </div>

      {children.map((child, i) => (
        <div key={i} className="flex flex-col gap-2">
          {i > 0 && (
            <span className="text-muted-foreground pl-1 text-xs font-semibold">{joiner}</span>
          )}
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1">
              <ConditionNode path={[...listPath, i]} depth={depth} />
            </div>
            <ItemActions
              listPath={listPath}
              index={i}
              count={children.length}
              child={child}
              canWrap={canNest}
            />
          </div>
        </div>
      ))}
      <FieldProblems path={listPath} />
      <FieldProblems path={path} />
    </div>
  );
}

function ItemActions({
  listPath,
  index,
  count,
  child,
  canWrap,
}: {
  listPath: Path;
  index: number;
  count: number;
  child: Json;
  canWrap: boolean;
}) {
  const { edit } = useBuilder();
  const at = [...listPath, index];
  const negated = isObject(child) && child.type === "not";
  const label = (s: string) => `${s} condition ${index + 1}`;
  return (
    <div className="flex shrink-0 flex-col gap-0.5 sm:flex-row">
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label={label("Move up")}
        disabled={index === 0}
        onClick={() => edit((s) => moveIn(s, listPath, index, index - 1))}
      >
        <ArrowUp aria-hidden />
      </Button>
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label={label("Move down")}
        disabled={index === count - 1}
        onClick={() => edit((s) => moveIn(s, listPath, index, index + 1))}
      >
        <ArrowDown aria-hidden />
      </Button>
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label={label("Duplicate")}
        onClick={() => edit((s) => insertIn(s, listPath, index + 1, structuredClone(getIn(s, at))))}
      >
        <Copy aria-hidden />
      </Button>
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label={label(negated ? "Remove NOT from" : "Negate")}
        aria-pressed={negated}
        onClick={() =>
          edit((s) => {
            const cur = getIn(s, at);
            return setIn(
              s,
              at,
              isObject(cur) && cur.type === "not" ? cur.condition : { type: "not", condition: cur },
            );
          })
        }
      >
        <SquareSlash aria-hidden />
      </Button>
      {isGroup(child) &&
      isObject(child) &&
      Array.isArray(child.conditions) &&
      child.conditions.length === 1 ? (
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label={label("Ungroup")}
          onClick={() =>
            edit((s) => setIn(s, at, (getIn(s, at) as { conditions: Json[] }).conditions[0]))
          }
        >
          <Ungroup aria-hidden />
        </Button>
      ) : (
        !isGroup(child) && (
          <Button
            variant="ghost"
            size="icon-xs"
            aria-label={label("Wrap in a group")}
            disabled={!canWrap}
            onClick={() => edit((s) => setIn(s, at, newGroup("any", getIn(s, at) as Json)))}
          >
            <FolderPlus aria-hidden />
          </Button>
        )
      )}
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label={label("Remove")}
        disabled={count === 1}
        title={count === 1 ? "A group needs at least one condition" : undefined}
        onClick={() => edit((s) => setIn(s, at, undefined))}
      >
        <Trash2 aria-hidden />
      </Button>
    </div>
  );
}

/**
 * The rule at `path` (e.g. entry.long). A missing rule offers "Add"; a single comparison can
 * grow into an AND / OR group.
 */
export function RuleEditor({
  path,
  title,
  description,
  addLabel,
}: {
  path: Path;
  title: string;
  description: string;
  addLabel: string;
}) {
  const { update, edit, indicators } = useBuilder();
  const [rule] = useAt(path);
  return (
    <div className="flex flex-col gap-2" data-path={JSON.stringify(path)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-medium">{title}</h4>
          <p className="text-muted-foreground text-xs">{description}</p>
        </div>
        <div className="flex gap-1">
          {rule === undefined ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => update(path, newCompare(indicators))}
            >
              <Plus aria-hidden /> {addLabel}
            </Button>
          ) : (
            <>
              {!isGroup(rule) && (
                <>
                  <Button
                    variant="outline"
                    size="xs"
                    onClick={() =>
                      edit((s) =>
                        setIn(s, path, {
                          type: "all",
                          conditions: [getIn(s, path), newCompare(indicators)],
                        }),
                      )
                    }
                  >
                    <Plus aria-hidden /> AND
                  </Button>
                  <Button
                    variant="outline"
                    size="xs"
                    onClick={() =>
                      edit((s) =>
                        setIn(s, path, {
                          type: "any",
                          conditions: [getIn(s, path), newCompare(indicators)],
                        }),
                      )
                    }
                  >
                    <Plus aria-hidden /> OR
                  </Button>
                </>
              )}
              {isGroup(rule) &&
                isObject(rule) &&
                Array.isArray(rule.conditions) &&
                rule.conditions.length === 1 && (
                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() =>
                      edit((s) =>
                        setIn(s, path, (getIn(s, path) as { conditions: Json[] }).conditions[0]),
                      )
                    }
                  >
                    <Ungroup aria-hidden /> Ungroup
                  </Button>
                )}
              <Button
                variant="ghost"
                size="xs"
                aria-label={`Remove ${title.toLowerCase()}`}
                onClick={() => update(path, undefined)}
              >
                <Trash2 aria-hidden /> Remove
              </Button>
            </>
          )}
        </div>
      </div>
      {rule !== undefined && <ConditionNode path={path} depth={0} />}
      {rule === undefined && <FieldProblems path={path} />}
    </div>
  );
}
