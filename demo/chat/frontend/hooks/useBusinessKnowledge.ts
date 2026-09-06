"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getStoredAuthToken } from "@/lib/auth";
import type { ModelProviderConfig } from "@/lib/config";
import {
  executeKnowledgeCommand, getKnowledgeDocuments, getKnowledgeStats, importKnowledgeFiles,
  knowledgeError, previewKnowledgeTableRecords, previewKnowledgeTableStructure, searchKnowledge, type ImportProgress, type KnowledgeCommand,
  type KnowledgeSearchScope,
} from "@/lib/businessKnowledge";

function useKnowledgeSession(currentUser: string) {
  const client = useQueryClient(), identifier = useId();
  const [token, setToken] = useState<string | null>(null);
  const key = useMemo(() => ["business-knowledge", currentUser, identifier], [currentUser, identifier]);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    const scope = new AbortController();
    controller.current = scope;
    setToken(getStoredAuthToken());
    return () => {
      scope.abort();
      void client.cancelQueries({ queryKey: key });
      client.removeQueries({ queryKey: key });
    };
  }, [client, key]);
  const signal = () => {
    if (!controller.current) throw new DOMException("Session unavailable", "AbortError");
    return controller.current.signal;
  };
  return { token: token || "", resolvingToken: token === null, key, client, signal, refresh: () => client.invalidateQueries({ queryKey: key }) };
}

type KnowledgeSession = ReturnType<typeof useKnowledgeSession>;

function useKnowledgeListing(session: KnowledgeSession, page: number, namespace: string) {
  const shared = { enabled: Boolean(session.token), retry: false, gcTime: 0, staleTime: 0, networkMode: "always" as const };
  const stats = useQuery({ ...shared, queryKey: [...session.key, "stats"],
    queryFn: ({ signal }) => getKnowledgeStats(session.token, signal) });
  const documents = useQuery({ ...shared, queryKey: [...session.key, "documents", page, namespace],
    queryFn: ({ signal }) => getKnowledgeDocuments(session.token, signal, page, namespace) });
  return { stats, documents };
}

function useKnowledgeSearch(session: KnowledgeSession) {
  const [query, setQuery] = useState<{ text: string; namespace: string; scope: KnowledgeSearchScope } | null>(null);
  const search = useQuery({
    queryKey: [...session.key, "search", query?.text, query?.namespace],
    queryFn: ({ signal }) => searchKnowledge(session.token, signal, query!.text, query!.namespace, query!.scope),
    enabled: Boolean(session.token && query?.text), retry: false, gcTime: 0, networkMode: "always",
  });
  return { search, searched: query !== null, searchQuery: query?.text || "", submitSearch: (text: string, namespace: string, scope: KnowledgeSearchScope) => {
    if (text.trim() && text.trim().length <= 1000) setQuery({ text: text.trim(), namespace, scope });
  } };
}

function useTableRecordPreview(session: KnowledgeSession) {
  const [query, setQuery] = useState<{ text: string; offset: number } | null>(null);
  const [tableName, setTableName] = useState<string | null>(null);
  const preview = useQuery({
    queryKey: [...session.key, "table-record-preview", query?.text, query?.offset],
    queryFn: ({ signal }) => previewKnowledgeTableRecords(session.token, signal, query!.text, query!.offset),
    enabled: Boolean(session.token && query?.text), retry: false, gcTime: 0, networkMode: "always",
  });
  const legacyStructure = preview.data?.legacy_structures.find((item) => item.table_name === tableName);
  const structure = useQuery({
    queryKey: [...session.key, "table-record-preview-structure", tableName],
    queryFn: ({ signal }) => previewKnowledgeTableStructure(session.token, signal, tableName!),
    enabled: Boolean(session.token && tableName && !legacyStructure), retry: false, gcTime: 0, networkMode: "always",
  });
  return {
    preview, structure, legacyStructure, selectedTableName: tableName, searched: query !== null,
    previewRecords: (value: string) => {
      const normalized = value.trim();
      if (normalized && normalized.length <= 100) { setQuery({ text: normalized, offset: 0 }); setTableName(null); }
    },
    setPreviewPage: (offset: number) => setQuery((previous) => previous && offset >= 0 ? { ...previous, offset } : previous),
    selectTable: (value: string) => setTableName(value),
  };
}

function useKnowledgeAction(session: KnowledgeSession, resetPage: () => void) {
  const action = useMutation({
    mutationFn: (command: KnowledgeCommand) => executeKnowledgeCommand(session.token, session.signal(), command),
    onSuccess: (_, command) => {
      if (session.signal().aborted || command.type === "export") return;
      if (command.type === "delete") resetPage();
      void session.refresh();
    },
    networkMode: "always",
  });
  const execute = async (command: KnowledgeCommand): Promise<unknown> => {
    try { return await action.mutateAsync(command); }
    catch { return null; } // useMutation exposes the error for the panel's live alert.
  };
  return { action, execute };
}

function useKnowledgeImport(session: KnowledgeSession, resetPage: () => void, modelProvider: ModelProviderConfig) {
  const [progress, setProgress] = useState<ImportProgress | null>(null);
  const stopping = useRef<AbortController | null>(null);
  const importing = progress !== null && ["running", "waiting", "stopping"].includes(progress.phase);
  const beginImport = async (files: readonly File[], namespace: string) => {
    if (!files.length || importing || !session.token) return;
    const stop = new AbortController(), signal = session.signal();
    stopping.current = stop;
    await importKnowledgeFiles(files, namespace.trim(), modelProvider, session.token, signal, stop.signal,
      (next) => { if (!signal.aborted) setProgress(next); });
    if (!signal.aborted) { resetPage(); void session.refresh(); }
  };
  const stopImport = () => {
    stopping.current?.abort();
    setProgress((previous) => previous ? { ...previous, phase: "stopping" } : previous);
  };
  return { progress, importing, beginImport, stopImport };
}

export function useBusinessKnowledge(currentUser: string, modelProvider: ModelProviderConfig) {
  const session = useKnowledgeSession(currentUser);
  const [page, setPage] = useState(0), [namespace, setNamespace] = useState("");
  const [restoreSummary, setRestoreSummary] = useState<{ overwritten: number; appended: number } | null>(null);
  const listing = useKnowledgeListing(session, page, namespace);
  const searching = useKnowledgeSearch(session);
  const tableRecords = useTableRecordPreview(session);
  const actions = useKnowledgeAction(session, () => setPage(0));
  const importing = useKnowledgeImport(session, () => setPage(0), modelProvider);
  const error = listing.stats.error || listing.documents.error || searching.search.error || actions.action.error;
  const tablePreviewError = tableRecords.preview.error || tableRecords.structure.error;
  const searchResults = (searching.search.data?.results || []).map((hit) => ({
    ...hit,
    retained_previous_version: hit.retained_previous_version === true,
  }));
  const tableRecordPreview = tableRecords.preview.data && {
    ...tableRecords.preview.data,
  };
  const rawTableStructure = tableRecords.legacyStructure || tableRecords.structure.data?.structure;
  const tableStructure = rawTableStructure && {
    ...rawTableStructure,
    fields: rawTableStructure.fields.map((field) => ({
      ...field,
      retained_previous_version: field.retained_previous_version === true,
    })),
  };
  return {
    authenticated: Boolean(session.token), resolvingToken: session.resolvingToken, stats: listing.stats.data?.stats,
    documents: listing.documents.data?.documents || [], total: listing.documents.data?.total || 0,
    loading: listing.stats.isFetching || listing.documents.isFetching,
    documentsLoading: listing.documents.isFetching, statsLoaded: listing.stats.isSuccess,
    error: error ? knowledgeError(error) : "", page, setPage, namespace,
    setNamespace: (value: string) => { setNamespace(value); setPage(0); },
    refresh: () => { actions.action.reset(); void session.refresh(); },
    searchResults, searchLoading: searching.search.isFetching,
    searched: searching.searched, searchQuery: searching.searchQuery, submitSearch: searching.submitSearch,
    tableRecordPreview: tableRecordPreview || null, tableRecordPreviewLoading: tableRecords.preview.isFetching,
    tableRecordPreviewSearched: tableRecords.searched, previewTableRecords: tableRecords.previewRecords,
    tableStructure: tableStructure || null, tableStructureLoading: tableRecords.structure.isFetching,
    selectedTableName: tableRecords.selectedTableName, selectPreviewTable: tableRecords.selectTable,
    setTablePreviewPage: tableRecords.setPreviewPage,
    tablePreviewError: tablePreviewError ? knowledgeError(tablePreviewError) : "",
    acting: actions.action.isPending,
    toggle: (enabled: boolean) => actions.execute({ type: "settings", enabled }),
    remove: async (id: number) => Boolean(await actions.execute({ type: "delete", id })),
    export: () => actions.execute({ type: "export" }), ...importing,
    restore: async (file: File) => {
      const result = await actions.execute({ type: "restore", file });
      if (!result || typeof result !== "object" || !("overwritten" in result) || !("appended" in result)) return false;
      setRestoreSummary({ overwritten: Number(result.overwritten), appended: Number(result.appended) });
      return true;
    },
    restoreSummary,
  };
}
