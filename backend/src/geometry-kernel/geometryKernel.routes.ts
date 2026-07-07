import { execFile } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import type { FastifyInstance, FastifyReply } from "fastify";
import {
  replyWithWorkspaceQueryError,
  resolveQueryWorkspaceContext,
  WorkspaceQueryError,
} from "../workspaces/workspaceQuery.js";

const execFileAsync = promisify(execFile);
const GEOMETRY_KERNEL_RUN_DIR = path.dirname(fileURLToPath(import.meta.url));
const BACKEND_BUILD_DIR = path.resolve(GEOMETRY_KERNEL_RUN_DIR, "..");
const BACKEND_ROOT = ["src", "dist"].includes(path.basename(BACKEND_BUILD_DIR))
  ? path.resolve(BACKEND_BUILD_DIR, "..")
  : path.resolve(process.cwd());
const REPO_ROOT = path.resolve(BACKEND_ROOT, "..");
const GEOMETRY_KERNEL_SRC_DIR = path.join(REPO_ROOT, "sate_agents", "geometry_kernel", "src");
const VALID_VIEWS = new Set(["summary", "faces", "boundaries", "panels", "equipment", "mounts", "warnings"]);
const VALID_SCOPES = new Set(["all", "mounts", "collisions", "openings"]);

type GeometryQuery = {
  view?: string
  versionId?: string
  workspaceDir?: string
  workspaceId?: string
};

type GeometryBody = {
  [key: string]: unknown
  versionId?: string
  workspaceDir?: string
  workspaceId?: string
};

export async function geometryKernelRoutes(fastify: FastifyInstance) {
  fastify.get<{ Querystring: GeometryQuery }>("/api/geometry-kernel/scene/inspect", async (req, reply) => {
    try {
      const workspace = await resolveQueryWorkspaceContext(req.query);
      return reply.send(await runGeometryKernelCli(["scene", "inspect", "--view", normalizeView(req.query.view), "--workspace-dir", workspace.workspaceDir]));
    } catch (err) {
      return replyWithWorkspaceQueryError(reply, err, "failed to inspect geometry scene");
    }
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/scene/sync", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, () => ["scene", "sync"], "failed to sync geometry scene");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/check", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => ["check", "--scope", normalizeScope(body?.scope)], "failed to check geometry scene");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/preview", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => {
      const args = ["preview", "--mode", "build"];
      addStringArg(args, body, "host", "--host");
      addNumberArg(args, body, "port", "--port");
      return args;
    }, "failed to build geometry preview");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/hull", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => {
      const args = ["hull", "set", "--template", stringField(body, "template", "hex-prism")];
      addNumberArg(args, body, "circumradius", "--circumradius");
      addNumberArg(args, body, "lengthZ", "--length-z");
      addNumberArg(args, body, "panelThickness", "--panel-thickness");
      return args;
    }, "failed to set geometry hull");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/equipment", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => {
      const args = ["equipment", "set", "--id", requiredString(body, "id"), "--dims", requiredString(body, "dims")];
      addStringArg(args, body, "category", "--category");
      addStringArg(args, body, "name", "--name");
      addNumberArg(args, body, "mass", "--mass");
      addNumberArg(args, body, "power", "--power");
      addStringArg(args, body, "bbox", "--bbox");
      addStringArg(args, body, "exactStep", "--exact-step");
      return args;
    }, "failed to set geometry equipment");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/mount", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => {
      const args = [
        "mount", "set",
        "--id", requiredString(body, "id"),
        "--equipment", requiredString(body, "equipment"),
        "--face", requiredString(body, "face"),
        "--uv", requiredString(body, "uv"),
        "--footprint-rect", requiredString(body, "footprintRect"),
      ];
      addNumberArg(args, body, "rot", "--rot");
      addNumberArg(args, body, "offset", "--offset");
      return args;
    }, "failed to set geometry mount");
  });

  fastify.post<{ Body: GeometryBody }>("/api/geometry-kernel/opening", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => {
      const args = [
        "opening", "set",
        "--id", requiredString(body, "id"),
        "--type", requiredString(body, "type"),
        "--panel", requiredString(body, "panel"),
        "--center-uv", requiredString(body, "centerUv"),
      ];
      addNumberArg(args, body, "radius", "--radius");
      addStringArg(args, body, "size", "--size");
      addStringArg(args, body, "purpose", "--purpose");
      return args;
    }, "failed to set geometry opening");
  });

  fastify.delete<{ Body: GeometryBody }>("/api/geometry-kernel/entity", async (req, reply) => {
    return runWorkspaceCommand(req.body, reply, body => ["entity", "delete", "--kind", requiredString(body, "kind"), "--id", requiredString(body, "id")], "failed to delete geometry entity");
  });
}

class GeometryKernelRequestError extends Error {}

async function runWorkspaceCommand(
  body: GeometryBody | undefined,
  reply: FastifyReply,
  buildArgs: (body: GeometryBody | undefined) => string[],
  fallbackMessage: string,
) {
  try {
    const args = buildArgs(body);
    const workspace = await resolveQueryWorkspaceContext({
      versionId: typeof body?.versionId === "string" ? body.versionId : undefined,
      workspaceDir: typeof body?.workspaceDir === "string" ? body.workspaceDir : undefined,
      workspaceId: typeof body?.workspaceId === "string" ? body.workspaceId : undefined,
    });
    return reply.send(await runGeometryKernelCli([...args, "--workspace-dir", workspace.workspaceDir]));
  } catch (err) {
    if (err instanceof WorkspaceQueryError) {
      return replyWithWorkspaceQueryError(reply, err, fallbackMessage);
    }
    const message = err instanceof Error ? err.message : fallbackMessage;
    return reply.status(err instanceof GeometryKernelRequestError ? 400 : 500).send({
      ok: false,
      error: message,
      errors: [{ message }],
    });
  }
}

async function runGeometryKernelCli(args: string[]) {
  const env = {
    ...process.env,
    PYTHONPATH: [GEOMETRY_KERNEL_SRC_DIR, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter),
  };
  try {
    const { stdout } = await execFileAsync("python3", ["-m", "geometry_kernel.cli", ...args], { env, maxBuffer: 1024 * 1024 * 8 });
    return parseCliJson(stdout) ?? {
      ok: false,
      errors: [{ message: "geometry kernel CLI returned no JSON payload" }],
    };
  } catch (err) {
    const stdout = typeof (err as { stdout?: unknown }).stdout === "string" ? (err as { stdout: string }).stdout : "";
    const parsed = parseCliJson(stdout);
    if (parsed) return parsed;
    return {
      ok: false,
      errors: [{ message: err instanceof Error ? err.message : "geometry kernel CLI failed" }],
    };
  }
}

function parseCliJson(stdout: string) {
  const text = stdout.trim();
  if (!text) return null;
  try {
    return JSON.parse(text) as Record<string, unknown>;
  } catch {
    const firstJson = text.indexOf("{");
    if (firstJson >= 0) {
      try {
        return JSON.parse(text.slice(firstJson)) as Record<string, unknown>;
      } catch {
        return null;
      }
    }
    return null
  }
}

function normalizeView(value: unknown) {
  return typeof value === "string" && VALID_VIEWS.has(value) ? value : "summary";
}

function normalizeScope(value: unknown) {
  return typeof value === "string" && VALID_SCOPES.has(value) ? value : "all";
}

function stringField(body: GeometryBody | undefined, key: string, fallback: string) {
  return typeof body?.[key] === "string" && String(body[key]).trim() ? String(body[key]) : fallback;
}

function requiredString(body: GeometryBody | undefined, key: string) {
  const value = body?.[key];
  if (typeof value !== "string" || !value.trim()) throw new GeometryKernelRequestError(`${key} is required`);
  return value;
}

function addStringArg(args: string[], body: GeometryBody | undefined, key: string, flag: string) {
  const value = body?.[key];
  if (typeof value === "string" && value.trim()) args.push(flag, value);
}

function addNumberArg(args: string[], body: GeometryBody | undefined, key: string, flag: string) {
  const value = body?.[key];
  if (typeof value === "number" && Number.isFinite(value)) args.push(flag, String(value));
}
