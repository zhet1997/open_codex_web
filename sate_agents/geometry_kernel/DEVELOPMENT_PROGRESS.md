# Geometry Kernel Development Progress

## 2026-07-06

### Phase 1: Path Migration
- Passed: moved the runtime kernel to `sate_agents/geometry_kernel` and flattened implementation modules under `src/`.
- Passed: backend Codex prompt integration and backend unit test path now use `sate_agents/geometry_kernel/src`.
- Passed: old deep `backend/workflow_agents/agents/geometry_kernel` runtime copy was removed after documents/examples were copied to the new root.
- Failed: none after migration cleanup.
- Next: keep historical docs updated if their text still mentions the old path as "current".

### Phase 2: Boundary Model
- Passed: model schema is now `geometry_scene/1.1` with `SurfaceFrameDef`, `BoundaryDef`, `LoopDef`, `EdgeDef`, `CurveDef`, `Panel.boundary_id`, and `FaceRegion.boundary_id`.
- Passed: JSON round-trip preserves boundary vertices, edge references, and explicit arc center/radius/direction/sweep.
- Passed: nested curve JSON emits `curve.type`, including explicit `type=arc`, `center_uv`, `radius_mm`, `direction`, and `sweep_deg`.
- Passed: thermal boundaries and simulation selections are modeled as `ThermalBoundaryDef` / `SimulationSelectionDef` and must reference `FaceRegion.id`.
- Failed: none in current unit tests.
- Next: add cylinder-specific boundary validation when non-plane templates are introduced.

### Phase 3: Hex Template And Checks
- Passed: `regular_hex_prism` template is implemented in `templates.py`, not core scene operations.
- Passed: template output counts are `surfaces=9`, `boundaries=22`, `panels=9`, `face_regions=16`.
- Passed: `check --scope all` validates boundary loops, panel materialization, face regions, mounts, openings, collisions, and compartment bounds.
- Failed: none in current unit/fixture/smoke tests.
- Next: expand partition editing operations beyond the built-in template partition.

### Phase 4: Preview
- Passed: preview operations are generated from panel boundaries plus equipment proxies.
- Passed: equipment with no bbox is placed from `MountDef.target_face_region_id` plus `mount_uv` and offset instead of falling back to the origin.
- Passed: CadQuery STEP generation still runs when available.
- Passed: if FreeCAD GLB export is unavailable, preview writes a valid direct GLB from the same operations and returns `ok=true` with a structured warning.
- Failed: initial CadQuery script used `Solid.union`; fixed by writing a compound and adding fallback for CadQuery runtime exceptions.
- Next: replace direct GLB fallback only when a reliable FreeCAD/importGLTF pipeline is guaranteed in the deployment image.

### Phase 5: CATCH Conversion
- Passed: CATCH fixture conversion preserves components, proxy geometry, exact STEP path metadata, and conversion report paths.
- Passed: legacy mount data now maps to `MountDef.target_face_region_id` when possible.
- Passed: unmapped mounts produce structured warnings with candidate `FaceRegion.id` values.
- Failed: legacy collision proxies required `collision_check=skip_legacy_catch_proxy`; this is intentional until real placement data is available.
- Next: wire production CATCH converter entrypoint to the same helper if a non-test converter appears elsewhere.

### Phase 6: Backend And Frontend Loop
- Passed: backend routes under `/api/geometry-kernel/*` run sync, check, preview, inspect, hull, equipment, mount, opening, and entity delete through the migrated CLI.
- Passed: backend API test directly exercises hull/sync/check/preview/inspect and then resolves/serves `01_geometry/live_preview.glb` through the model route.
- Passed: frontend geometry-kernel model workspace can run Sync, Check, Preview, show counts/findings, and open `/viewer?workspaceDir=<workspace>&glbPath=01_geometry/live_preview.glb`.
- Passed: TypeScript builds for backend and frontend.
- Failed: frontend build needs a root `config.json` with positive `server.port`, `frontend.port`, and `frontend.httpsPort`; verified by using a temporary minimal config and removing it after the build.
- Next: add API-level tests once backend test infrastructure covers Fastify route injection.

### Verification Commands
- `python -m pytest tests/unit tests/fixtures tests/smoke tests/test_cadquery_preview.py -q` passed with 17 tests.
- `python -m geometry_kernel.cli scene sync --workspace-dir /tmp/gk_acceptance` passed.
- `python -m geometry_kernel.cli check --workspace-dir /tmp/gk_acceptance --scope all` passed with zero errors.
- `python -m geometry_kernel.cli preview --workspace-dir /tmp/gk_acceptance --mode build` passed and wrote `/tmp/gk_acceptance/01_geometry/live_preview.glb` with 1456 bytes.
- Exact acceptance form from `sate_agents/geometry_kernel/src` also passed for sync/check/preview on `/tmp/gk_acceptance_exact`.
- Final acceptance form from `sate_agents/geometry_kernel/src` passed for sync/check/preview on `/tmp/gk_final_acceptance`; `/tmp/gk_final_acceptance/01_geometry/live_preview.glb` exists with 1456 bytes.
- Final `geometry_scene.json` contains two explicit arc edges in `B_EXAMPLE_CIRCULAR_LOOP_TWO_ARCS`, with `type=arc`, `center_uv`, `radius_mm`, `direction`, and `sweep_deg`.
- Hex fixture output counts were `surfaces=9`, `boundaries=22`, `panels=9`, `face_regions=16`.
- CATCH conversion output counts were `equipment=31`, `mounts=31`, `exact_step_count=31`, `mount_success_count=31`, `mount_failed_count=0`, `step_paths=31`.
- `npm run build` in `backend` passed.
- `node --import tsx --test tests/api/geometry-kernel/routes.test.ts` passed.
- `npx tsc -b` in `frontend` passed.
- `npx eslint src/pages/workspace/GeometryKernelPanel.tsx src/pages/workspace/WorkspaceStagePanel.tsx src/pages/agent/AgentWorkspacePanel.tsx` passed.
- `npm test -- --run tests/pages/workspace/workspaceVersion.test.ts` passed.
- `npm run build` in `frontend` passed with a temporary minimal root `config.json`, then the temporary file was removed.
- `npm run lint` for the full frontend still fails on pre-existing unrelated files such as `gnc_config/GncConfigEditor.tsx`, `gnc_flow/ConditionEdge.tsx`, `src/components/MagicRings.ts`, `src/pages/ComplianceCheckPanel.tsx`, and `src/three-webgpu.d.ts`.
- `npm test -- --run` for the full frontend still has one unrelated existing failure in `tests/pages/workspace/progressUtils.test.ts`.
