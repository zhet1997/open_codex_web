import { useCallback, useEffect, useMemo, useState } from "react"
import { joinApiPath } from "../../app/apiBase"
import type { WorkspaceIdentity } from "./workspaceVersion"
import "./GeometryKernelPanel.css"

type GeometryKernelPanelProps = {
  activeContext: WorkspaceIdentity & {
    versionDir?: string | null
    versionId?: string | null
    workspaceId?: string | null
  }
  apiBase?: string
  className?: string
  onOpenViewer: () => void
  onRefreshWorkspaceViews?: () => void
  viewerHref: string
}

type GeometryCliResponse<T = unknown> = {
  ok?: boolean
  data?: T
  errors?: GeometryFinding[]
  outputs?: Record<string, string>
  warnings?: GeometryFinding[]
}

type GeometrySummary = {
  counts?: Record<string, number>
  outputs?: Record<string, string>
  schema_version?: string
}

type GeometryFinding = {
  code?: string
  entity?: string
  message?: string
  severity?: string
  [key: string]: unknown
}

type GeometryCheckReport = {
  findings?: GeometryFinding[]
  ok?: boolean
  summary?: {
    errors?: number
    findings?: number
    warnings?: number
  }
}

type GeometryPreviewResult = {
  bytes?: number
  kind?: string
  output_path?: string
  preview_glb?: string
  preview_step?: string
  success?: boolean
  warnings?: GeometryFinding[]
}

const SUMMARY_KEYS = ["surfaces", "boundaries", "panels", "face_regions", "equipment", "mounts"] as const

function workspacePayload(activeContext: GeometryKernelPanelProps["activeContext"]) {
  return {
    ...(activeContext.versionDir ? { workspaceDir: activeContext.versionDir } : {}),
    ...(activeContext.workspaceId ? { workspaceId: activeContext.workspaceId } : {}),
    ...(activeContext.versionId ? { versionId: activeContext.versionId } : {}),
  }
}

function workspaceQuery(activeContext: GeometryKernelPanelProps["activeContext"]) {
  const params = new URLSearchParams()
  if (activeContext.versionDir) params.set("workspaceDir", activeContext.versionDir)
  if (activeContext.workspaceId) params.set("workspaceId", activeContext.workspaceId)
  if (activeContext.versionId) params.set("versionId", activeContext.versionId)
  const value = params.toString()
  return value ? `?${value}` : ""
}

function statusText(response: GeometryCliResponse | null, fallback: string) {
  if (!response) return fallback
  if (response.ok === false) return "失败"
  return "完成"
}

function findingTitle(finding: GeometryFinding) {
  return String(finding.code || finding.message || finding.entity || "finding")
}

function findingDetail(finding: GeometryFinding) {
  const entries = Object.entries(finding)
    .filter(([key, value]) => !["code", "message", "severity"].includes(key) && value !== undefined && value !== null)
    .slice(0, 4)
  return entries.map(([key, value]) => `${key}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`).join(" · ")
}

export function GeometryKernelPanel({
  activeContext,
  apiBase,
  className,
  onOpenViewer,
  onRefreshWorkspaceViews,
  viewerHref,
}: GeometryKernelPanelProps) {
  const [summary, setSummary] = useState<GeometrySummary | null>(null)
  const [checkReport, setCheckReport] = useState<GeometryCheckReport | null>(null)
  const [previewResult, setPreviewResult] = useState<GeometryPreviewResult | null>(null)
  const [busyAction, setBusyAction] = useState<"sync" | "check" | "preview" | null>(null)
  const [status, setStatus] = useState("等待几何数据")
  const versionDir = activeContext.versionDir ?? null
  const versionId = activeContext.versionId ?? null
  const workspaceId = activeContext.workspaceId ?? null
  const query = useMemo(() => workspaceQuery({ versionDir, versionId, workspaceId }), [versionDir, versionId, workspaceId])
  const canRun = !!versionDir

  const loadSummary = useCallback(() => {
    if (!versionDir) {
      setSummary(null)
      return Promise.resolve()
    }
    return fetch(`${joinApiPath(apiBase, "/geometry-kernel/scene/inspect")}${query}`, { cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.error ?? "读取几何摘要失败")
        return response.json() as Promise<GeometryCliResponse<GeometrySummary>>
      })
      .then(result => {
        if (result.ok === false) throw new Error(result.errors?.[0]?.message || "读取几何摘要失败")
        setSummary(result.data ?? null)
      })
  }, [apiBase, query, versionDir])

  const runAction = useCallback((action: "sync" | "check" | "preview") => {
    if (!canRun) return
    setBusyAction(action)
    setStatus(action === "sync" ? "正在同步几何场景" : action === "check" ? "正在执行几何检查" : "正在生成 live_preview.glb")
    const endpoint = action === "sync" ? "/geometry-kernel/scene/sync" : action === "check" ? "/geometry-kernel/check" : "/geometry-kernel/preview"
    const payload = workspacePayload({ versionDir, versionId, workspaceId })
    fetch(joinApiPath(apiBase, endpoint), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(action === "check" ? { ...payload, scope: "all" } : payload),
    })
      .then(async response => {
        const result = await response.json().catch(() => null) as GeometryCliResponse<GeometryCheckReport | GeometryPreviewResult> | null
        if (!response.ok) throw new Error(result?.errors?.[0]?.message || result?.warnings?.[0]?.message || "几何内核请求失败")
        return result
      })
      .then(result => {
        if (!result) throw new Error("几何内核没有返回结果")
        if (action === "check") setCheckReport((result.data ?? null) as GeometryCheckReport | null)
        if (action === "preview") setPreviewResult((result.data ?? null) as GeometryPreviewResult | null)
        setStatus(statusText(result, "完成"))
        onRefreshWorkspaceViews?.()
        return loadSummary()
      })
      .catch(error => {
        setStatus(error instanceof Error ? error.message : "几何内核请求失败")
      })
      .finally(() => setBusyAction(null))
  }, [apiBase, canRun, loadSummary, onRefreshWorkspaceViews, versionDir, versionId, workspaceId])

  useEffect(() => {
    let cancelled = false
    Promise.resolve()
      .then(() => {
        if (cancelled) return undefined
        setStatus(versionDir ? "正在读取几何摘要" : "等待几何工作区版本")
        return loadSummary()
      })
      .then(() => {
        if (!cancelled && versionDir) setStatus("摘要已加载")
      })
      .catch(error => {
        if (!cancelled) setStatus(error instanceof Error ? error.message : "读取几何摘要失败")
      })
    return () => {
      cancelled = true
    }
  }, [loadSummary, versionDir])

  const findings = checkReport?.findings ?? []
  const previewWarnings = previewResult?.warnings ?? []
  const rootClassName = ["geometry-kernel-panel", className].filter(Boolean).join(" ")

  return (
    <div className={rootClassName}>
      <div className="geometry-kernel-sidebar">
        <div className="geometry-kernel-head">
          <div>
            <strong>几何数据内核</strong>
            <span>{status}</span>
          </div>
          <button type="button" onClick={onOpenViewer} disabled={!viewerHref}>
            打开模型
          </button>
        </div>

        <div className="geometry-kernel-actions">
          <button type="button" disabled={!canRun || busyAction !== null} onClick={() => runAction("sync")}>
            {busyAction === "sync" ? "同步中" : "Sync"}
          </button>
          <button type="button" disabled={!canRun || busyAction !== null} onClick={() => runAction("check")}>
            {busyAction === "check" ? "检查中" : "Check"}
          </button>
          <button type="button" disabled={!canRun || busyAction !== null} onClick={() => runAction("preview")}>
            {busyAction === "preview" ? "生成中" : "Preview"}
          </button>
        </div>

        <div className="geometry-kernel-counts">
          {SUMMARY_KEYS.map(key => (
            <div key={key}>
              <strong>{summary?.counts?.[key] ?? "-"}</strong>
              <span>{key}</span>
            </div>
          ))}
        </div>

        <div className={`geometry-kernel-check ${checkReport?.ok === false ? "is-bad" : "is-ok"}`}>
          <strong>{checkReport ? (checkReport.ok ? "检查通过" : "检查未通过") : "检查结果"}</strong>
          <span>
            errors {checkReport?.summary?.errors ?? 0} · warnings {checkReport?.summary?.warnings ?? 0}
          </span>
        </div>

        <div className="geometry-kernel-findings">
          {findings.length ? findings.slice(0, 8).map((finding, index) => (
            <div key={`${findingTitle(finding)}-${index}`}>
              <strong>{finding.severity ?? "finding"} · {findingTitle(finding)}</strong>
              <span>{findingDetail(finding) || finding.message || "-"}</span>
            </div>
          )) : (
            <div>
              <strong>无检查项</strong>
              <span>运行 Check 后显示结构化结果</span>
            </div>
          )}
        </div>

        {previewResult ? (
          <div className="geometry-kernel-preview-meta">
            <strong>{previewResult.success ? "Preview 已生成" : "Preview 失败"}</strong>
            <span>{previewResult.kind ?? "preview"} · {previewResult.bytes ? `${previewResult.bytes} bytes` : "等待文件"}</span>
            {previewWarnings.map((warning, index) => (
              <small key={`${warning.code ?? "warning"}-${index}`}>{findingTitle(warning)}</small>
            ))}
          </div>
        ) : null}
      </div>

      <iframe className="geometry-kernel-viewer" title="geometry kernel preview" src={viewerHref} />
    </div>
  )
}
