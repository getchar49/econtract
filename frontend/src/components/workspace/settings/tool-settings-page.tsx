"use client";

import { useCallback, useState } from "react";
import {
  PlusIcon,
  PencilIcon,
  Trash2Icon,
  TerminalIcon,
  GlobeIcon,
  ServerIcon,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemTitle,
} from "@/components/ui/item";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/core/i18n/hooks";
import {
  useMCPConfig,
  useEnableMCPServer,
  useUpdateMCPServer,
  useAddMCPServer,
  useDeleteMCPServer,
} from "@/core/mcp/hooks";
import type { MCPServerConfig } from "@/core/mcp/types";
import { env } from "@/env";

import { SettingsSection } from "./settings-section";

const DEFAULT_SERVER_CONFIG: MCPServerConfig = {
  enabled: true,
  type: "stdio",
  command: "",
  args: [],
  env: {},
  url: "",
  description: "",
};

export function ToolSettingsPage() {
  const { t } = useI18n();
  const { config, isLoading, error } = useMCPConfig();
  const [editingServer, setEditingServer] = useState<{
    name: string;
    config: MCPServerConfig;
    isNew: boolean;
  } | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);

  const handleAddServer = useCallback(() => {
    setEditingServer({
      name: "",
      config: { ...DEFAULT_SERVER_CONFIG },
      isNew: true,
    });
  }, []);

  const handleEditServer = useCallback(
    (name: string, serverConfig: MCPServerConfig) => {
      setEditingServer({
        name,
        config: { ...serverConfig },
        isNew: false,
      });
    },
    [],
  );

  const isStaticMode = env.NEXT_PUBLIC_STATIC_WEBSITE_ONLY === "true";

  return (
    <SettingsSection
      title={t.settings.tools.title}
      description={t.settings.tools.description}
    >
      {isLoading ? (
        <div className="text-muted-foreground text-sm">{t.common.loading}</div>
      ) : error ? (
        <div>Error: {error.message}</div>
      ) : (
        <div className="flex w-full flex-col gap-4">
          {!isStaticMode && (
            <div className="flex justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={handleAddServer}
                id="add-mcp-server-btn"
              >
                <PlusIcon className="size-4" />
                {t.settings.tools.addServer}
              </Button>
            </div>
          )}
          {config &&
          Object.keys(config.mcp_servers).length > 0 ? (
            <MCPServerList
              servers={config.mcp_servers}
              onEdit={handleEditServer}
              onDelete={setDeleteConfirm}
              isStaticMode={isStaticMode}
            />
          ) : (
            <EmptyState />
          )}
        </div>
      )}

      {editingServer && (
        <MCPServerDialog
          serverName={editingServer.name}
          serverConfig={editingServer.config}
          isNew={editingServer.isNew}
          existingNames={
            config
              ? Object.keys(config.mcp_servers).filter(
                  (n) => n !== editingServer.name,
                )
              : []
          }
          onClose={() => setEditingServer(null)}
        />
      )}

      {deleteConfirm && (
        <DeleteConfirmDialog
          serverName={deleteConfirm}
          onClose={() => setDeleteConfirm(null)}
        />
      )}
    </SettingsSection>
  );
}

function EmptyState() {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-12 text-center">
      <ServerIcon className="text-muted-foreground/40 mb-3 size-10" />
      <div className="text-muted-foreground text-sm font-medium">
        {t.settings.tools.noServers}
      </div>
      <div className="text-muted-foreground/70 mt-1 text-xs">
        {t.settings.tools.noServersDescription}
      </div>
    </div>
  );
}

function MCPServerList({
  servers,
  onEdit,
  onDelete,
  isStaticMode,
}: {
  servers: Record<string, MCPServerConfig>;
  onEdit: (name: string, config: MCPServerConfig) => void;
  onDelete: (name: string) => void;
  isStaticMode: boolean;
}) {
  const { mutate: enableMCPServer } = useEnableMCPServer();
  return (
    <div className="flex w-full flex-col gap-3">
      {Object.entries(servers).map(([name, config]) => (
        <Item className="w-full" variant="outline" key={name}>
          <ItemContent>
            <ItemTitle>
              <div className="flex items-center gap-2">
                <TypeIcon type={config.type} />
                <div>{name}</div>
                <span className="bg-muted text-muted-foreground rounded px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider">
                  {config.type || "stdio"}
                </span>
              </div>
            </ItemTitle>
            <ItemDescription className="line-clamp-2">
              {config.description}
            </ItemDescription>
            {config.type === "stdio" && config.command && (
              <div className="text-muted-foreground/60 mt-1 font-mono text-xs">
                {config.command}
                {config.args && config.args.length > 0
                  ? ` ${config.args.join(" ")}`
                  : ""}
              </div>
            )}
            {(config.type === "http" || config.type === "sse") &&
              config.url && (
                <div className="text-muted-foreground/60 mt-1 font-mono text-xs truncate">
                  {config.url}
                </div>
              )}
          </ItemContent>
          <ItemActions>
            {!isStaticMode && (
              <>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => onEdit(name, config)}
                  id={`edit-mcp-${name}`}
                >
                  <PencilIcon className="size-3.5" />
                </Button>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => onDelete(name)}
                  className="text-destructive hover:text-destructive"
                  id={`delete-mcp-${name}`}
                >
                  <Trash2Icon className="size-3.5" />
                </Button>
              </>
            )}
            <Switch
              checked={config.enabled}
              disabled={isStaticMode}
              onCheckedChange={(checked) =>
                enableMCPServer({ serverName: name, enabled: checked })
              }
            />
          </ItemActions>
        </Item>
      ))}
    </div>
  );
}

function TypeIcon({ type }: { type: string }) {
  switch (type) {
    case "http":
    case "sse":
      return <GlobeIcon className="text-muted-foreground size-4" />;
    case "stdio":
    default:
      return <TerminalIcon className="text-muted-foreground size-4" />;
  }
}

// ---------------------------------------------------------------------------
// Edit / Add Dialog
// ---------------------------------------------------------------------------

function MCPServerDialog({
  serverName: initialName,
  serverConfig: initialConfig,
  isNew,
  existingNames,
  onClose,
}: {
  serverName: string;
  serverConfig: MCPServerConfig;
  isNew: boolean;
  existingNames: string[];
  onClose: () => void;
}) {
  const { t } = useI18n();
  const { mutateAsync: updateServer, isPending: isUpdating } =
    useUpdateMCPServer();
  const { mutateAsync: addServer, isPending: isAdding } = useAddMCPServer();

  const [name, setName] = useState(initialName);
  const [type, setType] = useState(initialConfig.type || "stdio");
  const [command, setCommand] = useState(initialConfig.command || "");
  const [argsText, setArgsText] = useState(
    (initialConfig.args || []).join("\n"),
  );
  const [envPairs, setEnvPairs] = useState<{ key: string; value: string }[]>(
    () => {
      const entries = Object.entries(initialConfig.env || {});
      return entries.length > 0
        ? entries.map(([key, value]) => ({ key, value }))
        : [];
    },
  );
  const [url, setUrl] = useState(initialConfig.url || "");
  const [description, setDescription] = useState(
    initialConfig.description || "",
  );
  const [nameError, setNameError] = useState("");

  const isSaving = isUpdating || isAdding;

  const handleSave = async () => {
    // Validate name
    const trimmedName = name.trim();
    if (!trimmedName) {
      setNameError(t.settings.tools.serverNameRequired);
      return;
    }
    if (isNew && existingNames.includes(trimmedName)) {
      setNameError(t.settings.tools.serverNameExists);
      return;
    }

    const args = argsText
      .split("\n")
      .map((a) => a.trim())
      .filter(Boolean);

    const envObj: Record<string, string> = {};
    for (const pair of envPairs) {
      if (pair.key.trim()) {
        envObj[pair.key.trim()] = pair.value;
      }
    }

    const serverConfig: MCPServerConfig = {
      enabled: initialConfig.enabled,
      type,
      command: type === "stdio" ? command : undefined,
      args: type === "stdio" ? args : undefined,
      env: type === "stdio" ? envObj : undefined,
      url: type !== "stdio" ? url : undefined,
      description,
    };

    try {
      if (isNew) {
        await addServer({ serverName: trimmedName, serverConfig });
      } else {
        await updateServer({ serverName: trimmedName, serverConfig });
      }
      onClose();
    } catch {
      // Error handled by react-query
    }
  };

  const addEnvPair = () => {
    setEnvPairs((prev) => [...prev, { key: "", value: "" }]);
  };

  const removeEnvPair = (index: number) => {
    setEnvPairs((prev) => prev.filter((_, i) => i !== index));
  };

  const updateEnvPair = (
    index: number,
    field: "key" | "value",
    value: string,
  ) => {
    setEnvPairs((prev) =>
      prev.map((pair, i) => (i === index ? { ...pair, [field]: value } : pair)),
    );
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>
            {isNew
              ? t.settings.tools.addServerTitle
              : t.settings.tools.editServerTitle}
          </DialogTitle>
          <DialogDescription>
            {isNew
              ? t.settings.tools.noServersDescription
              : `${t.settings.tools.editServer}: ${initialName}`}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-4 py-2">
          {/* Server Name */}
          <FieldGroup label={t.settings.tools.serverName}>
            <Input
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                setNameError("");
              }}
              placeholder={t.settings.tools.serverNamePlaceholder}
              disabled={!isNew}
              id="mcp-server-name"
            />
            {nameError && (
              <p className="text-destructive text-xs mt-1">{nameError}</p>
            )}
          </FieldGroup>

          {/* Transport Type */}
          <FieldGroup label={t.settings.tools.serverType}>
            <Select value={type} onValueChange={setType}>
              <SelectTrigger className="w-full" id="mcp-server-type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="stdio">stdio</SelectItem>
                <SelectItem value="http">http</SelectItem>
                <SelectItem value="sse">sse</SelectItem>
              </SelectContent>
            </Select>
          </FieldGroup>

          {/* stdio fields */}
          {type === "stdio" && (
            <>
              <FieldGroup label={t.settings.tools.command}>
                <Input
                  value={command}
                  onChange={(e) => setCommand(e.target.value)}
                  placeholder={t.settings.tools.commandPlaceholder}
                  id="mcp-server-command"
                />
              </FieldGroup>

              <FieldGroup label={t.settings.tools.args}>
                <Textarea
                  value={argsText}
                  onChange={(e) => setArgsText(e.target.value)}
                  placeholder={t.settings.tools.argsPlaceholder}
                  className="font-mono text-xs min-h-[72px]"
                  id="mcp-server-args"
                />
              </FieldGroup>

              <FieldGroup label={t.settings.tools.envVars}>
                <div className="flex flex-col gap-2">
                  {envPairs.map((pair, index) => (
                    <div key={index} className="flex items-center gap-2">
                      <Input
                        value={pair.key}
                        onChange={(e) =>
                          updateEnvPair(index, "key", e.target.value)
                        }
                        placeholder={t.settings.tools.envKeyPlaceholder}
                        className="font-mono text-xs flex-1"
                      />
                      <span className="text-muted-foreground text-xs">=</span>
                      <Input
                        value={pair.value}
                        onChange={(e) =>
                          updateEnvPair(index, "value", e.target.value)
                        }
                        placeholder={t.settings.tools.envValuePlaceholder}
                        className="font-mono text-xs flex-1"
                      />
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => removeEnvPair(index)}
                        className="text-destructive hover:text-destructive shrink-0"
                      >
                        <Trash2Icon className="size-3.5" />
                      </Button>
                    </div>
                  ))}
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={addEnvPair}
                    className="w-fit"
                  >
                    <PlusIcon className="size-3.5" />
                    {t.settings.tools.addEnvVar}
                  </Button>
                </div>
              </FieldGroup>
            </>
          )}

          {/* http/sse fields */}
          {(type === "http" || type === "sse") && (
            <FieldGroup label={t.settings.tools.url}>
              <Input
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder={t.settings.tools.urlPlaceholder}
                id="mcp-server-url"
              />
            </FieldGroup>
          )}

          {/* Description */}
          <FieldGroup label={t.settings.tools.descriptionField}>
            <Input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder={t.settings.tools.descriptionPlaceholder}
              id="mcp-server-description"
            />
          </FieldGroup>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button onClick={handleSave} disabled={isSaving}>
            {t.common.save}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Delete Confirm Dialog
// ---------------------------------------------------------------------------

function DeleteConfirmDialog({
  serverName,
  onClose,
}: {
  serverName: string;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const { mutateAsync: deleteServer, isPending } = useDeleteMCPServer();

  const handleDelete = async () => {
    try {
      await deleteServer({ serverName });
      onClose();
    } catch {
      // handled by react-query
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {t.settings.tools.deleteServer} &ldquo;{serverName}&rdquo;
          </DialogTitle>
          <DialogDescription>
            {t.settings.tools.deleteServerConfirm}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t.common.cancel}
          </Button>
          <Button
            variant="destructive"
            onClick={handleDelete}
            disabled={isPending}
          >
            {t.settings.tools.deleteServer}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function FieldGroup({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label className="text-sm font-medium">{label}</label>
      {children}
    </div>
  );
}
