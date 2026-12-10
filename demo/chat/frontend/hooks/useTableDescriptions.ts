"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelDescriptionJob,
  deleteDescriptionDocument,
  deleteTableDescription,
  emptyContent,
  exportDescriptions,
  fetchDescriptionDocuments,
  fetchDescriptionJob,
  fetchDescriptionStats,
  fetchTableDescription,
  fileError,
  importDescriptions,
  jobActive,
  linkTableDescription,
  listTableDescriptions,
  organizeDescriptions,
  pasteDescriptionText,
  restoreTableDescription,
  saveDescriptionSettings,
  saveTableDescription,
  setTableDescriptionStatus,
  unlinkTableDescription,
  uploadDescriptionFiles,
  type DescriptionContent,
  type DocumentItem,
  type Job,
  type StatsResponse,
  type TableDescriptionItem,
  type UploadResult,
} from "@/lib/tableDescriptions";
import { errorMessage } from "@/lib/knowledge-api";

const PAGE_SIZE = 30;
const POLL_MS = 1500;

type Filters = { q: string; status: string; link: string };

/** 「表描述」页签的全部数据与操作：总览、资料、整理任务、列表、当前打开的那条描述。 */
export function useTableDescriptions(currentUser: string | null) {
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [filters, setFilters] = useState<Filters>({ q: "", status: "", link: "" });
  const [page, setPage] = useState(0);
  const [items, setItems] = useState<TableDescriptionItem[]>([]);
  const [total, setTotal] = useState(0);
  const [listLoading, setListLoading] = useState(false);
  const [selected, setSelected] = useState<TableDescriptionItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const listRequest = useRef(0);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const loadOverview = useCallback(async () => {
    if (!currentUser) return;
    try {
      const [overview, listing] = await Promise.all([fetchDescriptionStats(), fetchDescriptionDocuments()]);
      if (!alive.current) return;
      setStats(overview);
      setDocuments(listing.documents);
      setJob((previous) => (jobActive(previous) ? previous : overview.job));
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    }
  }, [currentUser]);

  const loadList = useCallback(async () => {
    if (!currentUser) return;
    const request = ++listRequest.current;
    setListLoading(true);
    try {
      const result = await listTableDescriptions({
        q: filters.q.trim(), status: filters.status, link: filters.link, offset: page * PAGE_SIZE, limit: PAGE_SIZE,
      });
      if (!alive.current || request !== listRequest.current) return;
      setItems(result.items);
      setTotal(result.total);
    } catch (failure) {
      if (alive.current && request === listRequest.current) setError(errorMessage(failure));
    } finally {
      if (alive.current && request === listRequest.current) setListLoading(false);
    }
  }, [currentUser, filters, page]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  // 停顿 300 毫秒再按检索词查，免得每敲一个字都请求一次。
  useEffect(() => {
    const timer = window.setTimeout(() => void loadList(), filters.q ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [loadList, filters.q]);

  const active = jobActive(job);
  const jobId = job && job.id ? job.id : "";
  useEffect(() => {
    if (!active || !jobId) return;
    const timer = window.setInterval(async () => {
      try {
        const next = (await fetchDescriptionJob(jobId)).job;
        if (!alive.current) return;
        setJob(next);
        if (!jobActive(next)) {
          void loadOverview();
          void loadList();
        }
      } catch {
        /* 下一次轮询再试 */
      }
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, jobId, loadOverview, loadList]);

  const run = useCallback(async (operation: () => Promise<void>): Promise<boolean> => {
    setBusy(true);
    setError("");
    try {
      await operation();
      return true;
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
      return false;
    } finally {
      if (alive.current) setBusy(false);
    }
  }, []);

  const upload = useCallback(async (files: readonly File[]): Promise<{ results: UploadResult[]; ids: string[] }> => {
    const formats = stats?.formats || [];
    const results: UploadResult[] = [];
    const accepted: File[] = [];
    files.forEach((file) => {
      const reason = fileError(file, formats);
      if (reason) results.push({ filename: file.name, ok: false, error: reason });
      else accepted.push(file);
    });
    await run(async () => {
      results.push(...(await uploadDescriptionFiles(accepted)));
      await loadOverview();
    });
    return { results, ids: results.filter((item) => item.ok && item.id).map((item) => item.id as string) };
  }, [run, loadOverview, stats]);

  const paste = useCallback(async (title: string, text: string): Promise<string | null> => {
    let id: string | null = null;
    const ok = await run(async () => {
      const response = await pasteDescriptionText(title, text);
      id = response.document.id;
      await loadOverview();
    });
    return ok ? id : null;
  }, [run, loadOverview]);

  const organize = useCallback(async (ids: readonly string[]) => {
    if (!ids.length) return false;
    return run(async () => {
      setJob((await organizeDescriptions([...ids])).job);
    });
  }, [run]);

  const cancelJob = useCallback(async () => {
    if (!jobId) return;
    await run(async () => {
      setJob((await cancelDescriptionJob(jobId)).job);
    });
  }, [jobId, run]);

  const removeDocument = useCallback(async (id: string) => run(async () => {
    await deleteDescriptionDocument(id);
    await loadOverview();
  }), [run, loadOverview]);

  const open = useCallback(async (id: string) => {
    setDetailLoading(true);
    try {
      const detail = (await fetchTableDescription(id)).table;
      if (alive.current) setSelected(detail);
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    } finally {
      if (alive.current) setDetailLoading(false);
    }
  }, []);

  const close = useCallback(() => setSelected(null), []);
  const createDraft = useCallback(() => {
    setSelected({ ...emptyContent(), id: "", norm: "", status: "draft", origin: "manual", version: 0,
      created_at: "", updated_at: "", evidence_count: 0, document_count: 0, links: [], linked: false });
  }, []);

  const save = useCallback(async (id: string | null, content: DescriptionContent) => {
    let saved: TableDescriptionItem | null = null;
    const ok = await run(async () => {
      saved = (await saveTableDescription(id, content)).table;
      setSelected(saved);
      await Promise.all([loadOverview(), loadList()]);
    });
    return ok ? saved : null;
  }, [run, loadOverview, loadList]);

  const remove = useCallback(async (id: string) => run(async () => {
    await deleteTableDescription(id);
    setSelected((current) => (current && current.id === id ? null : current));
    await Promise.all([loadOverview(), loadList()]);
  }), [run, loadOverview, loadList]);

  const setStatusOf = useCallback(async (id: string, status: "draft" | "confirmed") => run(async () => {
    setSelected((await setTableDescriptionStatus(id, status)).table);
    await Promise.all([loadOverview(), loadList()]);
  }), [run, loadOverview, loadList]);

  const linkTo = useCallback(async (id: string, sourceId: string, physical: string) => run(async () => {
    await linkTableDescription(id, sourceId, physical);
    await open(id);
    void loadList();
  }), [run, open, loadList]);

  const unlinkFrom = useCallback(async (id: string, sourceId: string) => run(async () => {
    await unlinkTableDescription(id, sourceId);
    await open(id);
    void loadList();
  }), [run, open, loadList]);

  const restore = useCallback(async (id: string, version: number) => run(async () => {
    setSelected((await restoreTableDescription(id, version)).table);
    void loadList();
  }), [run, loadList]);

  const saveSettings = useCallback(async (enabled: boolean, confirmedOnly: boolean) => run(async () => {
    await saveDescriptionSettings(enabled, confirmedOnly);
    setStats((current) => (current ? { ...current, stats: { ...current.stats, enabled, confirmed_only: confirmedOnly } } : current));
  }), [run]);

  const exportFile = useCallback(() => run(async () => {
    const payload = (await exportDescriptions()).export;
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `表描述-${new Date().toISOString().slice(0, 10)}.json`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }), [run]);

  const importFile = useCallback(async (file: File) => run(async () => {
    const payload: unknown = JSON.parse(await file.text());
    await importDescriptions(payload);
    await Promise.all([loadOverview(), loadList()]);
  }), [run, loadOverview, loadList]);

  return {
    stats, documents, job, jobRunning: active,
    items, total, listLoading, page, pages: Math.max(1, Math.ceil(total / PAGE_SIZE)),
    ...filters,
    setQuery: (value: string) => setFilters((current) => ({ ...current, q: value })),
    setStatus: (value: string) => { setPage(0); setFilters((current) => ({ ...current, status: value })); },
    setLink: (value: string) => { setPage(0); setFilters((current) => ({ ...current, link: value })); },
    setPage,
    selected, detailLoading, open, close, createDraft,
    busy, error, clearError: () => setError(""),
    upload, paste, organize, cancelJob, removeDocument,
    save, remove, setStatusOf, linkTo, unlinkFrom, restore, saveSettings, exportFile, importFile,
    refresh: () => { void loadOverview(); void loadList(); },
  };
}

export type TableDescriptionModel = ReturnType<typeof useTableDescriptions>;
