import type { AIMessage, Message } from "@langchain/langgraph-sdk";
import type { ThreadsClient } from "@langchain/langgraph-sdk/client";
import { useStream } from "@langchain/langgraph-sdk/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import type { PromptInputMessage } from "@/components/ai-elements/prompt-input";

import { getAPIClient } from "../api";
import { getBackendBaseURL } from "../config";
import { useI18n } from "../i18n/hooks";
import type { FileInMessage } from "../messages/utils";
import type { LocalSettings } from "../settings";
import { useUpdateSubtask } from "../tasks/context";
import type { UploadedFileInfo } from "../uploads";
import { uploadFiles } from "../uploads";

import type { AgentThread, AgentThreadState } from "./types";

export type ToolEndEvent = {
  name: string;
  data: unknown;
};

export type ThreadStreamOptions = {
  threadId?: string | null | undefined;
  context: LocalSettings["context"];
  isMock?: boolean;
  onStart?: (threadId: string) => void;
  onFinish?: (state: AgentThreadState) => void;
  onToolEnd?: (event: ToolEndEvent) => void;
};

function getStreamErrorMessage(error: unknown): string {
  if (typeof error === "string" && error.trim()) {
    return error;
  }
  if (error instanceof Error && error.message.trim()) {
    return error.message;
  }
  if (typeof error === "object" && error !== null) {
    const message = Reflect.get(error, "message");
    if (typeof message === "string" && message.trim()) {
      return message;
    }
    const nestedError = Reflect.get(error, "error");
    if (nestedError instanceof Error && nestedError.message.trim()) {
      return nestedError.message;
    }
    if (typeof nestedError === "string" && nestedError.trim()) {
      return nestedError;
    }
  }
  return "Request failed.";
}


export function useThreadStream({
  threadId,
  context,
  isMock,
  onStart,
  onFinish,
  onToolEnd,
}: ThreadStreamOptions) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const updateSubtask = useUpdateSubtask();

  const [onStreamThreadId, setOnStreamThreadId] = useState(() => threadId);
  const threadIdRef = useRef<string | null>(threadId ?? null);
  const startedRef = useRef(false);

  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [values, setValues] = useState<AgentThreadState>({} as any);

  const listeners = useRef({ onStart, onFinish, onToolEnd });
  useEffect(() => {
    listeners.current = { onStart, onFinish, onToolEnd };
  }, [onStart, onFinish, onToolEnd]);

  useEffect(() => {
    const normalizedThreadId = threadId ?? null;
    if (!normalizedThreadId) {
      startedRef.current = false;
      setOnStreamThreadId(normalizedThreadId);
    }
    threadIdRef.current = normalizedThreadId;
  }, [threadId]);

  const _handleOnStart = useCallback((id: string) => {
    if (!startedRef.current) {
      listeners.current.onStart?.(id);
      startedRef.current = true;
    }
  }, []);

  const [isUploading, setIsUploading] = useState(false);
  const abortControllerRef = useRef<AbortController | null>(null);

  const stop = useCallback(async () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsLoading(false);
  }, []);

  const sendMessage = useCallback(
    async (
      threadIdParam: string,
      messageParam: PromptInputMessage,
      extraContext?: Record<string, unknown>,
    ) => {
      if (isLoading) return;

      const text = messageParam.text.trim();
      let payload: any;
      try {
        payload = JSON.parse(text);
      } catch (e) {
        toast.error("Invalid JSON payload");
        return;
      }

      setIsLoading(true);
      setError(null);
      _handleOnStart(threadIdParam);

      // Create optimistic user message
      const userMsgId = `human-${Date.now()}`;
      setMessages(prev => [
        ...prev,
        { type: "human", id: userMsgId, content: [{ type: "text", text: payload.message || "..." }] }
      ]);

      abortControllerRef.current = new AbortController();

      try {
        const response = await fetch(`${getBackendBaseURL()}/api/chat/stream`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token") || ""}`
          },
          body: JSON.stringify(payload),
          signal: abortControllerRef.current.signal,
        });

        if (!response.ok) {
          throw new Error("Failed to start stream");
        }

        const reader = response.body?.getReader();
        const decoder = new TextDecoder();
        if (!reader) throw new Error("No reader available");

        let buffer = "";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() ?? "";
          
          let currentEvent = "";
          for (const line of lines) {
            if (line.startsWith("event: ")) {
              currentEvent = line.slice(7).trim();
            } else if (line.startsWith("data: ")) {
              const dataStr = line.slice(6).trim();
              if (!dataStr) continue;
              
              try {
                const data = JSON.parse(dataStr);
                
                if (currentEvent === "message") {
                  if (data.type === "ai") {
                    setMessages(prev => {
                      const msgs = [...prev];
                      const existingIdx = msgs.findIndex(m => m.id === data.id);
                      if (existingIdx !== -1) {
                        msgs[existingIdx] = { ...msgs[existingIdx], content: data.content };
                      } else {
                        msgs.push({ type: "ai", id: data.id, content: data.content });
                      }
                      return msgs;
                    });
                  } else if (data.type === "tool") {
                     setMessages(prev => {
                        const msgs = [...prev];
                        const existingIdx = msgs.findIndex(m => m.id === data.id);
                        if (existingIdx !== -1) {
                           msgs[existingIdx] = { ...msgs[existingIdx], content: data.content };
                        } else {
                           msgs.push({
                              type: "tool",
                              id: data.id,
                              content: data.content,
                              name: data.name,
                              tool_call_id: data.tool_call_id
                           });
                        }
                        return msgs;
                     });
                  }
                } else if (currentEvent === "tool_call") {
                  setMessages(prev => {
                    const msgs = [...prev];
                    const existingIdx = msgs.findIndex(m => m.id === data.id);
                    if (existingIdx !== -1) {
                      msgs[existingIdx] = { ...msgs[existingIdx], tool_calls: data.tool_calls };
                    } else {
                      msgs.push({ type: "ai", id: data.id, content: "", tool_calls: data.tool_calls });
                    }
                    return msgs;
                  });
                  // update subtask if needed
                  for (const tc of data.tool_calls || []) {
                    if (tc.name === "task") {
                       updateSubtask({
                         id: tc.id,
                         subagent_type: tc.args.subagent_type,
                         description: tc.args.description,
                         prompt: tc.args.prompt,
                         status: "in_progress",
                       });
                    }
                  }
                } else if (currentEvent === "values") {
                  setValues(prev => ({
                    ...prev,
                    title: data.title || prev.title,
                    artifacts: data.artifacts || prev.artifacts
                  }));
                } else if (currentEvent === "end") {
                  listeners.current.onFinish?.(values);
                } else if (currentEvent === "error") {
                  toast.error(data.message || "Stream error");
                }
              } catch (e) {
                // ignore JSON parse errors for incomplete chunks
              }
            }
          }
        }
      } catch (err: any) {
        if (err.name !== 'AbortError') {
          setError(err);
          toast.error(getStreamErrorMessage(err));
        }
      } finally {
        setIsLoading(false);
        abortControllerRef.current = null;
        void queryClient.invalidateQueries({ queryKey: ["threads", "search"] });
      }
    },
    [isLoading, _handleOnStart, queryClient, updateSubtask]
  );

  const mergedThread = {
    messages,
    isLoading,
    isThreadLoading: false,
    error,
    values,
    stop
  };

  return [mergedThread, sendMessage, isUploading] as const;
}

export function useThreads(
  params: Parameters<ThreadsClient["search"]>[0] = {
    limit: 50,
    sortBy: "updated_at",
    sortOrder: "desc",
    select: ["thread_id", "updated_at", "values"],
  },
) {
  const apiClient = getAPIClient();
  return useQuery<AgentThread[]>({
    queryKey: ["threads", "search", params],
    queryFn: async () => {
      const maxResults = params.limit;
      const initialOffset = params.offset ?? 0;
      const DEFAULT_PAGE_SIZE = 50;

      // Preserve prior semantics: if a non-positive limit is explicitly provided,
      // delegate to a single search call with the original parameters.
      if (maxResults !== undefined && maxResults <= 0) {
        const response = await apiClient.threads.search<AgentThreadState>(params);
        return response as AgentThread[];
      }

      const pageSize =
        typeof maxResults === "number" && maxResults > 0
          ? Math.min(DEFAULT_PAGE_SIZE, maxResults)
          : DEFAULT_PAGE_SIZE;

      const threads: AgentThread[] = [];
      let offset = initialOffset;

      while (true) {
        if (typeof maxResults === "number" && threads.length >= maxResults) {
          break;
        }

        const currentLimit =
          typeof maxResults === "number"
            ? Math.min(pageSize, maxResults - threads.length)
            : pageSize;

        if (typeof maxResults === "number" && currentLimit <= 0) {
          break;
        }

        const response = (await apiClient.threads.search<AgentThreadState>({
          ...params,
          limit: currentLimit,
          offset,
        })) as AgentThread[];

        threads.push(...response);

        if (response.length < currentLimit) {
          break;
        }

        offset += response.length;
      }

      return threads;
    },
    refetchOnWindowFocus: false,
  });
}

export function useDeleteThread() {
  const queryClient = useQueryClient();
  const apiClient = getAPIClient();
  return useMutation({
    mutationFn: async ({ threadId }: { threadId: string }) => {
      await apiClient.threads.delete(threadId);

      const response = await fetch(
        `${getBackendBaseURL()}/api/threads/${encodeURIComponent(threadId)}`,
        {
          method: "DELETE",
        },
      );

      if (!response.ok) {
        const error = await response
          .json()
          .catch(() => ({ detail: "Failed to delete local thread data." }));
        throw new Error(error.detail ?? "Failed to delete local thread data.");
      }
    },
    onSuccess(_, { threadId }) {
      queryClient.setQueriesData(
        {
          queryKey: ["threads", "search"],
          exact: false,
        },
        (oldData: Array<AgentThread> | undefined) => {
          if (oldData == null) {
            return oldData;
          }
          return oldData.filter((t) => t.thread_id !== threadId);
        },
      );
    },
    onSettled() {
      void queryClient.invalidateQueries({ queryKey: ["threads", "search"] });
    },
  });
}

export function useRenameThread() {
  const queryClient = useQueryClient();
  const apiClient = getAPIClient();
  return useMutation({
    mutationFn: async ({
      threadId,
      title,
    }: {
      threadId: string;
      title: string;
    }) => {
      await apiClient.threads.updateState(threadId, {
        values: { title },
      });
    },
    onSuccess(_, { threadId, title }) {
      queryClient.setQueriesData(
        {
          queryKey: ["threads", "search"],
          exact: false,
        },
        (oldData: Array<AgentThread>) => {
          return oldData.map((t) => {
            if (t.thread_id === threadId) {
              return {
                ...t,
                values: {
                  ...t.values,
                  title,
                },
              };
            }
            return t;
          });
        },
      );
    },
  });
}
