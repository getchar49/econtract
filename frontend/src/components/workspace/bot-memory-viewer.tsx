"use client";

import { useState, useTransition } from "react";
import {
  BrainIcon,
  ClockIcon,
  DatabaseIcon,
  Loader2Icon,
  SearchIcon,
  ShieldAlertIcon,
  SparklesIcon,
  UserIcon,
  XCircleIcon,
} from "lucide-react";

import { fetchBotMemory, MemoryNotFoundError } from "@/core/memory/api";
import type { UserMemory } from "@/core/memory/types";

// ─── Section card ─────────────────────────────────────────────────────────────

function SectionCard({
  icon,
  label,
  summary,
  updatedAt,
}: {
  icon: React.ReactNode;
  label: string;
  summary: string;
  updatedAt: string;
}) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-white/10 bg-white/5 p-4 backdrop-blur-sm transition-all hover:border-white/20 hover:bg-white/8">
      <div className="flex items-center gap-2 text-sm font-semibold text-white/80">
        <span className="text-indigo-400">{icon}</span>
        {label}
      </div>
      {summary ? (
        <p className="text-sm leading-relaxed text-white/70">{summary}</p>
      ) : (
        <p className="text-sm italic text-white/30">— empty —</p>
      )}
      {updatedAt && (
        <div className="flex items-center gap-1 text-xs text-white/30">
          <ClockIcon className="size-3" />
          {updatedAt}
        </div>
      )}
    </div>
  );
}

// ─── Facts table ──────────────────────────────────────────────────────────────

function FactsTable({ facts }: { facts: UserMemory["facts"] }) {
  if (!facts.length) {
    return <p className="text-sm italic text-white/30">No facts stored yet.</p>;
  }
  return (
    <div className="overflow-x-auto rounded-xl border border-white/10">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-white/10 bg-white/5 text-left text-xs font-semibold uppercase tracking-wider text-white/40">
            <th className="px-4 py-2">Content</th>
            <th className="px-4 py-2">Category</th>
            <th className="px-4 py-2">Confidence</th>
            <th className="px-4 py-2">Created</th>
          </tr>
        </thead>
        <tbody>
          {facts.map((fact, i) => (
            <tr
              key={fact.id}
              className={`border-b border-white/5 transition-colors hover:bg-white/5 ${i % 2 === 0 ? "" : "bg-white/[0.02]"}`}
            >
              <td className="max-w-xs px-4 py-2 text-white/80">{fact.content}</td>
              <td className="px-4 py-2">
                <span className="rounded-full bg-indigo-500/20 px-2 py-0.5 text-xs font-medium text-indigo-300">
                  {fact.category}
                </span>
              </td>
              <td className="px-4 py-2">
                <div className="flex items-center gap-2">
                  <div className="h-1.5 w-16 overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full bg-indigo-400"
                      style={{ width: `${fact.confidence * 100}%` }}
                    />
                  </div>
                  <span className="text-xs text-white/50">
                    {Math.round(fact.confidence * 100)}%
                  </span>
                </div>
              </td>
              <td className="whitespace-nowrap px-4 py-2 text-xs text-white/40">
                {fact.createdAt || "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ─── Memory display ───────────────────────────────────────────────────────────

function MemoryDisplay({ memory, botId }: { memory: UserMemory; botId: string }) {
  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-white">
            <BrainIcon className="size-5 text-indigo-400" />
            Memory for{" "}
            <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-sm text-indigo-300">
              {botId}
            </code>
          </h2>
          <p className="mt-1 text-xs text-white/40">
            Schema v{memory.version} · Last updated: {memory.lastUpdated || "unknown"}
          </p>
        </div>
      </div>

      {/* User context */}
      <section>
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-white/50">
          <UserIcon className="size-3.5" />
          User Context
        </h3>
        <div className="grid gap-3 sm:grid-cols-3">
          <SectionCard
            icon={<DatabaseIcon className="size-4" />}
            label="Work Context"
            summary={memory.user.workContext.summary}
            updatedAt={memory.user.workContext.updatedAt}
          />
          <SectionCard
            icon={<UserIcon className="size-4" />}
            label="Personal Context"
            summary={memory.user.personalContext.summary}
            updatedAt={memory.user.personalContext.updatedAt}
          />
          <SectionCard
            icon={<SparklesIcon className="size-4" />}
            label="Top of Mind"
            summary={memory.user.topOfMind.summary}
            updatedAt={memory.user.topOfMind.updatedAt}
          />
        </div>
      </section>

      {/* History context */}
      <section>
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-white/50">
          <ClockIcon className="size-3.5" />
          History Context
        </h3>
        <div className="grid gap-3 sm:grid-cols-3">
          <SectionCard
            icon={<ClockIcon className="size-4" />}
            label="Recent Months"
            summary={memory.history.recentMonths.summary}
            updatedAt={memory.history.recentMonths.updatedAt}
          />
          <SectionCard
            icon={<ClockIcon className="size-4" />}
            label="Earlier Context"
            summary={memory.history.earlierContext.summary}
            updatedAt={memory.history.earlierContext.updatedAt}
          />
          <SectionCard
            icon={<DatabaseIcon className="size-4" />}
            label="Long-Term Background"
            summary={memory.history.longTermBackground.summary}
            updatedAt={memory.history.longTermBackground.updatedAt}
          />
        </div>
      </section>

      {/* Facts */}
      <section>
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-white/50">
          <SparklesIcon className="size-3.5" />
          Facts ({memory.facts.length})
        </h3>
        <FactsTable facts={memory.facts} />
      </section>
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

export function BotMemoryViewer() {
  const [botId, setBotId] = useState("");
  const [memory, setMemory] = useState<UserMemory | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();
  const [fetchedBotId, setFetchedBotId] = useState<string | null>(null);

  function reset() {
    setMemory(null);
    setNotFound(false);
    setErrorMsg(null);
    setFetchedBotId(null);
  }

  function handleFetch() {
    const trimmed = botId.trim();
    if (!trimmed) return;
    reset();

    startTransition(async () => {
      try {
        const data = await fetchBotMemory(trimmed);
        setMemory(data);
        setFetchedBotId(trimmed);
      } catch (err) {
        if (err instanceof MemoryNotFoundError) {
          setNotFound(true);
          setFetchedBotId(trimmed);
        } else {
          setErrorMsg(err instanceof Error ? err.message : "Unknown error");
        }
      }
    });
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") handleFetch();
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-6 py-10">
      {/* Page title */}
      <div className="flex flex-col gap-1">
        <h1 className="flex items-center gap-3 text-2xl font-bold text-white">
          <div className="flex size-10 items-center justify-center rounded-xl bg-indigo-500/20 ring-1 ring-indigo-500/30">
            <BrainIcon className="size-5 text-indigo-400" />
          </div>
          Bot Memory Viewer
        </h1>
        <p className="text-sm text-white/40">
          Inspect the persisted memory for any bot by its ID.
        </p>
      </div>

      {/* Search row */}
      <div
        id="bot-memory-search-row"
        className="flex flex-col gap-3 sm:flex-row"
      >
        <div className="relative flex-1">
          <SearchIcon className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-white/30" />
          <input
            id="bot-id-input"
            type="text"
            placeholder="Enter bot_id (e.g. default)"
            value={botId}
            onChange={(e) => setBotId(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isPending}
            className="w-full rounded-xl border border-white/10 bg-white/5 py-2.5 pl-9 pr-4 text-sm text-white placeholder-white/30 outline-none ring-0 transition-all focus:border-indigo-500/50 focus:bg-white/8 focus:ring-1 focus:ring-indigo-500/30 disabled:opacity-50"
          />
          {botId && (
            <button
              onClick={() => {
                setBotId("");
                reset();
              }}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-white/30 transition-colors hover:text-white/60"
            >
              <XCircleIcon className="size-4" />
            </button>
          )}
        </div>
        <button
          id="fetch-memory-btn"
          onClick={handleFetch}
          disabled={isPending || !botId.trim()}
          className="flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all hover:bg-indigo-500 hover:shadow-indigo-500/30 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {isPending ? (
            <>
              <Loader2Icon className="size-4 animate-spin" />
              Fetching…
            </>
          ) : (
            <>
              <BrainIcon className="size-4" />
              Fetch Memory
            </>
          )}
        </button>
      </div>

      {/* Result area */}
      <div
        id="memory-result-area"
        className="min-h-[200px]"
      >
        {/* 404 empty state */}
        {notFound && (
          <div
            id="memory-not-found"
            className="flex flex-col items-center gap-4 rounded-2xl border border-amber-500/20 bg-amber-500/5 py-16 text-center"
          >
            <div className="flex size-14 items-center justify-center rounded-2xl bg-amber-500/10 ring-1 ring-amber-500/20">
              <ShieldAlertIcon className="size-7 text-amber-400" />
            </div>
            <div>
              <p className="text-base font-semibold text-white/80">
                No memory found
              </p>
              <p className="mt-1 text-sm text-white/40">
                Bot{" "}
                <code className="rounded bg-white/10 px-1 font-mono text-amber-300">
                  {fetchedBotId}
                </code>{" "}
                hasn&apos;t had any conversations yet.
              </p>
            </div>
          </div>
        )}

        {/* Generic error */}
        {errorMsg && (
          <div
            id="memory-error"
            className="flex items-center gap-3 rounded-xl border border-red-500/20 bg-red-500/5 px-5 py-4 text-sm text-red-300"
          >
            <XCircleIcon className="size-5 shrink-0 text-red-400" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* Memory data */}
        {memory && fetchedBotId && (
          <div
            id="memory-data"
            className="animate-in fade-in slide-in-from-bottom-2 duration-300"
          >
            <MemoryDisplay memory={memory} botId={fetchedBotId} />
          </div>
        )}

        {/* Idle placeholder */}
        {!memory && !notFound && !errorMsg && !isPending && (
          <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-white/10 py-20 text-white/20">
            <BrainIcon className="size-10" />
            <p className="text-sm">Enter a bot ID above and click Fetch Memory</p>
          </div>
        )}
      </div>
    </div>
  );
}
