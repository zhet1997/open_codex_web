import assert from "node:assert/strict"
import Fastify from "fastify"
import fs from "node:fs/promises"
import path from "node:path"
import { beforeEach, describe, it } from "node:test"
import { createTestConfig } from "../../helpers/testConfig.js"
import { TEST_DATA_ROOT, resetTestData } from "../../helpers/resetTestData.js"

const REPO_ROOT = path.resolve(process.cwd(), "..")
const ROOT_CONFIG_PATH = path.join(REPO_ROOT, "config.json")

function userRoot() {
  return path.join(TEST_DATA_ROOT, "users", "default")
}

function workspaceDir() {
  return path.join(userRoot(), "geometry_kernel_api_case")
}

async function createGeometryKernelTestServer() {
  await ensureRootConfig()
  const [{ geometryKernelRoutes }, { registerModelRoutes }, { enterRequestContext }] = await Promise.all([
    import("../../../src/geometry-kernel/index.js"),
    import("../../../src/workspaces/model.routes.js"),
    import("../../../src/server/requestContext.js"),
  ])
  const fastify = Fastify({ logger: false })
  fastify.addHook("onRequest", async () => {
    enterRequestContext({
      userId: "default",
      userWorkspaceRoot: userRoot(),
      workspaceRootOverride: userRoot(),
    })
  })
  await fastify.register(geometryKernelRoutes)
  registerModelRoutes(fastify)
  await fastify.ready()
  return fastify
}

async function ensureRootConfig() {
  const existing = await fs.stat(ROOT_CONFIG_PATH).then(stat => stat.isFile()).catch(() => false)
  if (existing) return
  await fs.writeFile(ROOT_CONFIG_PATH, JSON.stringify(createTestConfig({ server: { port: 3002 } }), null, 2), "utf-8")
}

async function removeRootConfigIfCreatedForTest() {
  const raw = await fs.readFile(ROOT_CONFIG_PATH, "utf-8").catch(() => "")
  if (raw.includes("test-openai-api-key") && raw.includes("test-chat-api-key")) {
    await fs.rm(ROOT_CONFIG_PATH, { force: true })
  }
}

describe("geometry kernel routes", () => {
  beforeEach(async () => {
    await resetTestData()
    await fs.mkdir(path.join(workspaceDir(), "00_inputs"), { recursive: true })
  })

  it("runs hull, sync, check, preview, inspect, and serves the live preview GLB", async () => {
    const server = await createGeometryKernelTestServer()

    try {
      const hullResponse = await server.inject({
        method: "POST",
        payload: {
          workspaceDir: workspaceDir(),
          template: "hex-prism",
          circumradius: 600,
          lengthZ: 900,
          panelThickness: 12,
        },
        url: "/api/geometry-kernel/hull",
      })
      assert.equal(hullResponse.statusCode, 200)
      assert.equal(hullResponse.json().ok, true)

      const syncResponse = await server.inject({
        method: "POST",
        payload: { workspaceDir: workspaceDir() },
        url: "/api/geometry-kernel/scene/sync",
      })
      assert.equal(syncResponse.statusCode, 200)
      assert.equal(syncResponse.json().ok, true)

      const checkResponse = await server.inject({
        method: "POST",
        payload: { workspaceDir: workspaceDir(), scope: "all" },
        url: "/api/geometry-kernel/check",
      })
      const check = checkResponse.json()
      assert.equal(checkResponse.statusCode, 200)
      assert.equal(check.ok, true)
      assert.equal(check.data.summary.errors, 0)

      const previewResponse = await server.inject({
        method: "POST",
        payload: { workspaceDir: workspaceDir() },
        url: "/api/geometry-kernel/preview",
      })
      const preview = previewResponse.json()
      assert.equal(previewResponse.statusCode, 200)
      assert.equal(preview.ok, true)
      assert.equal(preview.data.success, true)
      assert.ok(preview.data.bytes > 0)
      assert.ok((await fs.stat(path.join(workspaceDir(), "01_geometry", "live_preview.glb"))).size > 0)

      const inspectResponse = await server.inject({
        method: "GET",
        url: `/api/geometry-kernel/scene/inspect?workspaceDir=${encodeURIComponent(workspaceDir())}&view=summary`,
      })
      const inspect = inspectResponse.json()
      assert.equal(inspectResponse.statusCode, 200)
      assert.equal(inspect.ok, true)
      assert.deepEqual(inspect.data.counts, {
        boundaries: 22,
        compartments: 2,
        equipment: 0,
        face_regions: 16,
        mounts: 0,
        openings: 0,
        panels: 9,
        simulation_selections: 0,
        surfaces: 9,
        thermal_boundaries: 0,
      })

      const modelResponse = await server.inject({
        method: "GET",
        url: `/api/workspace/model?workspaceDir=${encodeURIComponent(workspaceDir())}&glbPath=${encodeURIComponent("01_geometry/live_preview.glb")}`,
      })
      assert.equal(modelResponse.statusCode, 200)
      assert.equal(modelResponse.json().glbPath, path.join(workspaceDir(), "01_geometry", "live_preview.glb"))

      const fileResponse = await server.inject({
        method: "GET",
        url: modelResponse.json().modelUrl,
      })
      assert.equal(fileResponse.statusCode, 200)
      assert.equal(fileResponse.headers["content-type"], "model/gltf-binary")
      assert.ok(fileResponse.rawPayload.length > 0)
    } finally {
      await server.close()
      await removeRootConfigIfCreatedForTest()
    }
  })
})
