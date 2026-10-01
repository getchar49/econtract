"use client";

import { useState, useTransition } from "react";

import {
  BrainIcon,
  Loader2Icon,
  SearchIcon,
  ShieldAlertIcon,
  XCircleIcon,
} from "lucide-react";
import { Streamdown } from "streamdown";

import { useI18n } from "@/core/i18n/hooks";
import { fetchBotMemory, MemoryNotFoundError } from "@/core/memory/api";
import { useMemory } from "@/core/memory/hooks";
import type { UserMemory } from "@/core/memory/types";
import { streamdownPlugins } from "@/core/streamdown/plugins";
import { pathOfThread } from "@/core/threads/utils";
import { formatTimeAgo } from "@/core/utils/datetime";

import { SettingsSection } from "./settings-section";

function confidenceToLevelKey(confidence: unknown): {
  key: "veryHigh" | "high" | "normal" | "unknown";
  value?: number;
} {
  if (typeof confidence !== "number" || !Number.isFinite(confidence)) {
    return { key: "unknown" };
  }
  const value = Math.min(1, Math.max(0, confidence));
  if (value >= 0.85) return { key: "veryHigh", value };
  if (value >= 0.65) return { key: "high", value };
  return { key: "normal", value };
}

function formatMemorySection(
  title: string,
  summary: string,
  updatedAt: string | undefined,
  t: ReturnType<typeof useI18n>["t"],
): string {
  const content =
    summary.trim() ||
    `<span class="text-muted-foreground">${t.settings.memory.markdown.empty}</span>`;
  return [
    `### ${title}`,
    content,
    "",
    updatedAt &&
      `> ${t.settings.memory.markdown.updatedAt}: \`${formatTimeAgo(updatedAt)}\``,
  ]
    .filter(Boolean)
    .join("\n");
}

function memoryToMarkdown(
  memory: UserMemory,
  t: ReturnType<typeof useI18n>["t"],
) {
  const parts: string[] = [];

  parts.push(`## ${t.settings.memory.markdown.overview}`);
  parts.push(
    `- **${t.common.lastUpdated}**: \`${formatTimeAgo(memory.lastUpdated)}\``,
  );

  parts.push(`\n## ${t.settings.memory.markdown.userContext}`);
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.work,
      memory.user.workContext.summary,
      memory.user.workContext.updatedAt,
      t,
    ),
  );
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.personal,
      memory.user.personalContext.summary,
      memory.user.personalContext.updatedAt,
      t,
    ),
  );
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.topOfMind,
      memory.user.topOfMind.summary,
      memory.user.topOfMind.updatedAt,
      t,
    ),
  );

  parts.push(`\n## ${t.settings.memory.markdown.historyBackground}`);
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.recentMonths,
      memory.history.recentMonths.summary,
      memory.history.recentMonths.updatedAt,
      t,
    ),
  );
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.earlierContext,
      memory.history.earlierContext.summary,
      memory.history.earlierContext.updatedAt,
      t,
    ),
  );
  parts.push(
    formatMemorySection(
      t.settings.memory.markdown.longTermBackground,
      memory.history.longTermBackground.summary,
      memory.history.longTermBackground.updatedAt,
      t,
    ),
  );

  parts.push(`\n## ${t.settings.memory.markdown.facts}`);
  if (memory.facts.length === 0) {
    parts.push(
      `<span class="text-muted-foreground">${t.settings.memory.markdown.empty}</span>`,
    );
  } else {
    parts.push(
      [
        `| ${t.settings.memory.markdown.table.category} | ${t.settings.memory.markdown.table.confidence} | ${t.settings.memory.markdown.table.content} | ${t.settings.memory.markdown.table.source} | ${t.settings.memory.markdown.table.createdAt} |`,
        "|---|---|---|---|---|",
        ...memory.facts.map((f) => {
          const { key, value } = confidenceToLevelKey(f.confidence);
          const levelLabel =
            t.settings.memory.markdown.table.confidenceLevel[key];
          const confidenceText =
            typeof value === "number" ? `${levelLabel}` : levelLabel;
          return `| ${upperFirst(f.category)} | ${confidenceText} | ${f.content} | [${t.settings.memory.markdown.table.view}](${pathOfThread(f.source)}) | ${formatTimeAgo(f.createdAt)} |`;
        }),
      ].join("\n"),
    );
  }

  const markdown = parts.join("\n\n");

  // Ensure every level-2 heading (##) is preceded by a horizontal rule.
  const lines = markdown.split("\n");
  const out: string[] = [];
  let i = 0;
  for (const line of lines) {
    i++;
    if (i !== 1 && line.startsWith("## ")) {
      if (out.length === 0 || out[out.length - 1] !== "---") {
        out.push("---");
      }
    }
    out.push(line);
  }

  return out.join("\n");
}

// ─── Bot ID lookup panel ──────────────────────────────────────────────────────

function BotMemoryLookup({ t }: { t: ReturnType<typeof useI18n>["t"] }) {
  const [botId, setBotId] = useState("");
  const [result, setResult] = useState<UserMemory | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [fetchedId, setFetchedId] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  function reset() {
    setResult(null);
    setNotFound(false);
    setErrorMsg(null);
    setFetchedId(null);
  }

  function handleFetch() {
    const id = botId.trim();
    if (!id) return;
    reset();
    startTransition(async () => {
      try {
        const data = await fetchBotMemory(id);
        setResult(data);
        setFetchedId(id);
      } catch (err) {
        if (err instanceof MemoryNotFoundError) {
          setNotFound(true);
          setFetchedId(id);
        } else {
          setErrorMsg(err instanceof Error ? err.message : "Unknown error");
        }
      }
    });
  }

  return (
    <div className="flex flex-col gap-3">
      {/* Input + button row */}
      <div className="flex gap-2">
        <div className="relative flex-1">
          <SearchIcon className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            id="bot-id-input"
            type="text"
            placeholder="Enter bot_id (e.g. default)"
            value={botId}
            onChange={(e) => {
              setBotId(e.target.value);
              reset();
            }}
            onKeyDown={(e) => e.key === "Enter" && handleFetch()}
            disabled={isPending}
            className="h-9 w-full rounded-md border bg-transparent py-1 pl-8 pr-3 text-sm shadow-sm outline-none placeholder:text-muted-foreground focus:ring-1 focus:ring-ring disabled:opacity-50"
          />
        </div>
        <button
          id="fetch-memory-btn"
          onClick={handleFetch}
          disabled={isPending || !botId.trim()}
          className="inline-flex h-9 items-center gap-1.5 rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {isPending ? (
            <Loader2Icon className="size-3.5 animate-spin" />
          ) : (
            <BrainIcon className="size-3.5" />
          )}
          {isPending ? "Fetching…" : "Fetch Memory"}
        </button>
      </div>

      {/* 404 empty state */}
      {notFound && (
        <div
          id="memory-not-found"
          className="flex items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-600 dark:text-amber-400"
        >
          <ShieldAlertIcon className="size-4 shrink-0" />
          <span>
            No memory found for bot{" "}
            <code className="rounded bg-muted px-1 font-mono text-xs">
              {fetchedId}
            </code>
            . Start a conversation first.
          </span>
        </div>
      )}

      {/* Generic error */}
      {errorMsg && (
        <div
          id="memory-fetch-error"
          className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
        >
          <XCircleIcon className="size-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Result */}
      {result && fetchedId && (
        <div id="memory-fetch-result" className="flex flex-col gap-1">
          <p className="text-xs text-muted-foreground">
            Memory for{" "}
            <code className="rounded bg-muted px-1 font-mono text-xs">
              {fetchedId}
            </code>
          </p>
          <div className="rounded-lg border p-4">
            <Streamdown
              className="size-full [&>*:first-child]:mt-0 [&>*:last-child]:mb-0"
              {...streamdownPlugins}
            >
              {memoryToMarkdown(result, t)}
            </Streamdown>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Main settings page ───────────────────────────────────────────────────────

export function MemorySettingsPage() {
  const { t } = useI18n();
  const { memory, isLoading, error } = useMemory();
  return (
    <>
      {/* ── Lookup by bot_id ── */}
      <SettingsSection
        title="Fetch Bot Memory"
        description="Enter a bot ID to inspect its persisted memory file."
      >
        <BotMemoryLookup t={t} />
      </SettingsSection>

      {/* ── Current bot's memory ── */}
      <SettingsSection
        title={t.settings.memory.title}
        description={t.settings.memory.description}
      >
        {isLoading ? (
          <div className="text-muted-foreground text-sm">
            {t.common.loading}
          </div>
        ) : error ? (
          <div>Error: {error.message}</div>
        ) : !memory ? (
          <div className="text-muted-foreground text-sm">
            {t.settings.memory.empty}
          </div>
        ) : (
          <div className="rounded-lg border p-4">
            <Streamdown
              className="size-full [&>*:first-child]:mt-0 [&>*:last-child]:mb-0"
              {...streamdownPlugins}
            >
              {memoryToMarkdown(memory, t)}
            </Streamdown>
          </div>
        )}
      </SettingsSection>
    </>
  );
}

function upperFirst(str: string) {
  return str.charAt(0).toUpperCase() + str.slice(1);
}
