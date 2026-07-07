# 几何数据内核补充开发文档与远程 Codex 提示词

本文是对《几何数据内核新版本开发文档》的增量补充，不重复第一份文档已经确定的 CLI 名称、基础目录、基础数据对象和两个验收案例。本文只说明当前远程实现没有满足要求的地方、补充材料带来的新增设计约束，以及下一轮远程 Codex CLI 开发应如何稳定推进。

参考材料：

- `几何数据内核新版本开发文档.md`
- `geometry_boundary_design.md`
- `hex_prism_geometry_example.json`
- `几何数据内核理解迭代.md`
- 远程现状路径：`ssh work-server-5090-ali:/data/wqn/open_codex_web/backend/workflow_agents/agents/geometry_kernel`

## 1. 本轮必须纠偏的三件事

### 1.1 核心层不能出现算例专用函数

当前实现里 `scene_ops.py` 有 `set_hex_prism_hull()`，这是错误方向。六棱柱只是验收案例和模板示例，不应该成为核心操作层的硬编码函数。

下一轮应改为：

- 核心层提供通用能力：`set_hull_from_template()`、`build_primitive_surfaces()`、`apply_partition_split()`、`derive_face_regions()`。
- 模板层提供模板定义：`regular_hex_prism`、`box_cubesat` 等。
- 测试 fixture 可以调用模板，但核心操作层不能有 `hex_prism` 算例名绑定的专用逻辑。
- `hull set --template hex-prism` 可以继续作为 CLI 入口，但 CLI 内部应走模板注册表或模板 builder，不直接调用算例函数。

建议目标结构：

```text
scene_ops.py
  set_hull_from_template(scene, template_id, params)
  set_face(...)
  set_equipment(...)
  set_mount(...)
  set_opening(...)

templates.py
  TEMPLATE_REGISTRY
  build_regular_hex_prism_scene(...)
  build_box_cubesat_scene(...)

test_fixtures.py
  write_hex_prism_fixture(...)
  write_catch_conversion_fixture(...)
```

### 1.2 路径和包结构需要迁移

用户明确不希望 agent 内核继续放在：

```text
backend/workflow_agents/agents/geometry_kernel/src/geometry_kernel
```

下一轮应迁移到仓库根目录下：

```text
/data/wqn/open_codex_web/
  sate_agents/
    geometry_kernel/
      pyproject.toml
      src/
        __init__.py
        model.py
        scene_io.py
        scene_ops.py
        templates.py
        normalize.py
        checks.py
        preview.py
        cli.py
        test_fixtures.py
      tests/
```

关键要求：

- `src/` 下直接放源码文件，不再嵌套 `src/geometry_kernel/`。
- `backend/` 后续只保留 Web 后端接口，不放 agent 内核源码。
- 后端如需调用几何内核，通过 `PYTHONPATH=/data/wqn/open_codex_web/sate_agents/geometry_kernel/src` 或包安装方式调用。
- 迁移后更新所有测试、系统 prompt、前后端配置中引用旧路径的地方。

### 1.3 必须做成前后端完整闭环

当前只是 CLI 包和一个默认 GLB 路径常量，不能算“前后端完整几何内核”。

下一轮至少补齐：

- 后端 API 调用几何内核 CLI 或 Python API。
- 前端工作区能看到几何场景状态、运行 sync/check/preview、打开实时 GLB。
- 操作后能刷新 `01_geometry/live_preview.glb`，并让 `/viewer?workspaceDir=...&glbPath=01_geometry/live_preview.glb` 可用。
- preview 失败时 API 和 CLI 必须返回 `ok=false`，不能外层 `ok=true`、内层 `success=false`。

最小 API 建议：

```text
GET  /api/geometry-kernel/scene/inspect?workspaceDir=...&view=summary|faces|equipment|mounts|warnings
POST /api/geometry-kernel/scene/sync
POST /api/geometry-kernel/check
POST /api/geometry-kernel/preview
POST /api/geometry-kernel/hull
POST /api/geometry-kernel/equipment
POST /api/geometry-kernel/mount
POST /api/geometry-kernel/opening
DELETE /api/geometry-kernel/entity
```

前端最小入口：

- geometry kernel 工作区的“结果预览”默认打开 `01_geometry/live_preview.glb`。
- 增加一个几何内核面板或工具区，能触发 `sync/check/preview`。
- 显示检查报告摘要和错误列表。
- 显示 face/equipment/mount 列表，便于 agent 和用户确认当前状态。

## 2. 新增核心模型约束：Face / Boundary / FaceRegion

补充材料明确要求安装面不能依赖 CAD BRep face index，也不能只用字符串 loop。核心模型必须显式拆分：

```text
Surface/Face = 无限解析几何面
Boundary     = 挂在 Surface 上的 UV 闭合边界
Panel        = 物理板件，负责材料、厚度和实体化
FaceRegion   = Surface + Boundary + Panel + Cabin + Side 的工程安装单元
```

### 2.1 必须新增 Boundary 数据对象

当前模型里 `FaceRegionDef.outer_loop` 只是字符串，这是不够的。应新增 `BoundaryDef`、`LoopDef`、`VertexDef`、`EdgeDef`、`CurveDef`。

建议首版结构：

```python
@dataclass
class BoundaryDef:
    id: str
    surface_id: str
    coordinate_space: Literal["surface_uv"] = "surface_uv"
    role: str = "face_region_boundary"
    outer_loop: LoopDef
    inner_loops: list[LoopDef] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

@dataclass
class LoopDef:
    vertices: dict[str, VertexDef]
    edges: list[EdgeDef]
    winding: Literal["cw", "ccw"] = "ccw"

@dataclass
class VertexDef:
    uv: tuple[float, float]

@dataclass
class EdgeDef:
    id: str
    from_vertex: str
    to_vertex: str
    curve: CurveDef

@dataclass
class CurveDef:
    curve_type: Literal["line", "arc"]
    center_uv: tuple[float, float] | None = None
    radius_mm: float | None = None
    direction: Literal["cw", "ccw"] | None = None
    sweep_deg: float | None = None
```

JSON 字段可用 `from`/`to`，Python 内部可用 `from_vertex`/`to_vertex`，序列化层负责映射，避免和 Python 关键字冲突。

### 2.2 Surface 必须有 frame

当前 `SurfaceDef.parameters` 太自由，无法稳定计算 UV 到 3D，也无法做 footprint 和实体化。

平面 surface 必须支持：

```json
{
  "origin_3d": [0, 0, 0],
  "u_axis_3d": [1, 0, 0],
  "v_axis_3d": [0, 1, 0],
  "normal_axis_3d": [0, 0, 1]
}
```

计算公式固定为：

```text
P(u, v) = origin_3d + u * u_axis_3d + v * v_axis_3d
```

圆柱 surface 首版至少要明确：

```text
axis = Z
origin_3d
radius_mm
theta_zero_axis_3d
axis_unit_3d
uv = (theta_deg, z_mm)
```

### 2.3 FaceRegion 必须引用 boundary_id

当前 `FaceRegionDef` 只有 `outer_loop: str` 和 `inner_loops: list[str]`，应改为明确引用：

```python
@dataclass
class FaceRegionDef:
    id: str
    surface_id: str
    panel_id: str
    boundary_id: str
    cabin_id: str | None
    surface_side: Literal["+N", "-N"]
    side_role: Literal["inner", "outer", "partition_side", "tube_outer"]
    mountable: bool
    requested_region_id: str | None = None
    aliases: list[str] = field(default_factory=list)
```

安装、热边界、selection、仿真选择都只能引用 `FaceRegion.id`，不能引用 `Surface.id`、`Panel.id` 或 CAD face index。

### 2.4 Panel 和 FaceRegion 不可混淆

补充材料强调：分舱生成多个 FaceRegion，不应把一个物理 Panel 切成多个实体。

必须实现：

- `Panel.boundary_id` 表示完整物理板件边界。
- `FaceRegion.boundary_id` 表示某个舱内可安装区域边界。
- 一个 `Panel` 可以对应多个 `FaceRegion`。
- 厚度、材料、实体化属于 `Panel`，不属于 `FaceRegion`。
- `solidization.split_face_regions_do_not_split_solid = true` 是六棱柱侧板这类场景的默认语义。

## 3. 六棱柱示例的新验收口径

`hex_prism_geometry_example.json` 给出的细化方案与第一份文档略有不同。下一轮应以它为“边界模型验收参考”，而不是继续沿用当前远程实现的粗略 bbox 方案。

### 3.1 示例几何口径

示例设定：

```text
正六棱柱外壳
六边形边长 1000 mm
外接圆半径 1000 mm
轴线方向 Z
轴向长度 1000 mm
z_range = [-500, 500]
横向隔板 z = 0
隔板法向 +Z
CABIN_A = z < 0
CABIN_B = z > 0
```

示例对象数量：

```text
surfaces = 9
boundaries = 22
panels = 9
face_regions = 16
```

其中：

- 6 个侧板 surface。
- 2 个端板 surface。
- 1 个 partition surface。
- 6 个完整侧板 boundary。
- 12 个侧板分舱 face region boundary。
- 2 个端板完整 boundary。
- 1 个 partition 完整 boundary。
- 1 个圆弧 boundary 示例，用于验证 arc 表达能力。
- 6 个侧板 panel + 2 个端板 panel + 1 个 partition panel。
- 12 个侧板舱内 face region + 2 个端板舱内 face region + 2 个 partition side face region。

### 3.2 对当前实现的具体替换要求

当前远程实现的问题：

- 生成 19 个 face region，但没有真实 boundary。
- 使用 `CompartmentDef.bbox` 粗略描述舱室，不能表达六边形舱体内边界。
- 侧板 surface 只有 `edge_xy` 和 `z_range`，没有标准 frame。
- preview 只显示 equipment box，不显示 panel、partition、boundary。

下一轮应改为：

- 六棱柱模板根据 frame 生成 9 个 surface。
- 每个物理 panel 生成完整 panel boundary。
- partition `z=0` 只切分 side panel 的 FaceRegion boundary，不切分物理 panel。
- 端板只属于各自相邻舱：负 Z 端板属于 CABIN_A，正 Z 端板属于 CABIN_B。
- partition 生成两个 FaceRegion：`surface_side=-N` 属于 CABIN_A，`surface_side=+N` 属于 CABIN_B。
- mount 示例必须能引用 `FR_CABIN_A_SIDE_00_INNER`，`mount_uv=[500,-250]`，并用矩形 UV footprint 检查是否落在 boundary 内。

## 4. Boundary / FaceRegion 校验必须补齐

下一轮 `check --scope all` 应新增以下检查，不替代第一份文档里的碰撞检查，而是补在它之前。

### 4.1 Boundary 检查

必须检查：

- 每个 vertex 有合法 `uv`。
- 每个 edge 的 `from`/`to` 引用同一 loop 内存在的 vertex。
- edge 列表必须形成闭合链。
- line edge 端点不能重合。
- arc edge 必须有 `center_uv`、`radius_mm`、`direction`、`sweep_deg`。
- arc edge 的起点和终点必须在同一个圆上。
- outer_loop 不得自交。
- inner_loop 必须完全在 outer_loop 内。

首版可先稳定支持：

- line 多边形。
- 由两段 180 度 arc 组成的圆孔 loop。

### 4.2 FaceRegion 检查

必须检查：

- `surface_id` 存在。
- `panel_id` 存在。
- `boundary_id` 存在。
- `boundary.surface_id == face_region.surface_id`。
- `cabin_id` 存在或明确允许为全局结构。
- `surface_side` 只能是 `+N` 或 `-N`。
- `mountable` 必须是 boolean。
- mount 只能引用 `face_region.id`。

### 4.3 Panel 实体化检查

必须检查：

- `thickness.value_mm > 0`。
- `panel.boundary_id` 存在。
- plane panel 的 UV loop 可以映射成有效 3D face。
- plane panel 加厚后体积大于 0。
- cylinder panel 半径偏置合法。
- FaceRegion 分裂不导致物理 panel 被拆成多个 solid，除非显式配置允许。

## 5. Preview 必须从 Boundary 和 Panel 生成

当前 preview 只把 equipment bbox 转为 box，必须重写。

### 5.1 Panel preview

Plane panel 生成流程：

```text
读取 Panel.boundary_id
读取 Boundary.outer_loop.vertices/edges
使用 Surface.frame 将 UV 点映射到 3D
生成 CadQuery wire/face
按 Panel.thickness 和 thicken_direction 加厚
导出为 STEP
再由 FreeCAD 导出 GLB
```

Cylinder panel 首版可只支持完整圆筒：

```text
radius = surface.radius_mm
height = z_range
thickness = panel.thickness
生成薄壁圆筒代理
```

如果复杂圆柱 boundary 尚未实现，必须给出 warning，而不是静默生成错误几何。

### 5.2 Equipment preview

Equipment 继续支持 proxy box，但位置来源应清晰：

- 如果有 `proxy_geometry.bbox`，直接用 bbox。
- 如果只有 mount + dims，则根据 `target_face_region_id`、`mount_uv`、`surface_side`、`offset_mm` 推导 3D placement。
- 后续再导入 exact STEP，不影响首版 proxy preview。

### 5.3 GLB 验收

`preview --mode build` 必须满足：

- 成功时外层 JSON `ok=true` 且内部 `success=true`。
- 失败时外层 JSON `ok=false`。
- `01_geometry/live_preview.glb` 存在且非空。
- 六棱柱案例中能看到外壳 8 块 panel、partition panel、10 个 equipment。
- 如果 CadQuery 或 FreeCAD 不可用，检查应明确指出依赖缺失，并让测试环境安装或跳过标记可控，不能假装成功。

## 6. CATCH 转换补充要求

当前 CATCH 转换只保留组件和 STEP 路径，mount 没有真正转成 `MountDef`。

下一轮必须补：

- 旧 `mount.install_face_id` 尝试映射到新 `FaceRegion.id`。
- 映射成功时生成 `MountDef`，不能只存 metadata。
- 映射失败时写入 `conversion_report.json`，字段至少包括：
  - `component_id`
  - `legacy_install_face_id`
  - `legacy_component_face_id`
  - `reason`
  - `candidate_face_regions`
  - `failed_field`
  - `suggested_fix`
- `conversion_report.json` 增加统计：
  - `component_count`
  - `equipment_count`
  - `mount_success_count`
  - `mount_failed_count`
  - `exact_step_count`
  - `warning_count`
- 转换后必须能执行：

```bash
python -m geometry_kernel.cli scene sync --workspace-dir <catch_workspace>
python -m geometry_kernel.cli check --workspace-dir <catch_workspace> --scope all
python -m geometry_kernel.cli preview --workspace-dir <catch_workspace> --mode build
```

如果 CATCH 的旧安装面无法全部映射，允许 `check` 报 warning，但不允许静默丢 mount。

## 7. 前后端补齐任务

### 7.1 后端职责

后端只作为 Web API 层，不承载 agent 内核源码。

实现建议：

- 新增 `backend/src/routes/geometryKernel.routes.ts` 或同等位置。
- 后端通过子进程调用 `python -m geometry_kernel.cli ...`，或通过轻量 Python API 包装。
- 所有接口返回结构化 JSON，与 CLI 返回格式保持一致。
- 接口必须透传 `workspace_dir`、`outputs`、`warnings`、`errors`。
- preview 失败时 HTTP 仍可返回 200，但 JSON `ok=false`；前端要显示失败原因。

### 7.2 前端职责

最小可用界面：

- geometry kernel 工作区默认模型路径为 `01_geometry/live_preview.glb`。
- 工具区提供 `同步场景`、`运行检查`、`生成预览` 三个动作。
- 显示 scene summary。
- 显示 face region 列表，至少包含 `id/panel_id/boundary_id/cabin_id/surface_side/mountable`。
- 显示 equipment 和 mount 列表。
- 显示 check findings。
- preview 成功后打开或刷新现有 `/viewer`。

不用新建 3D viewer，继续复用现有 `/viewer`。

## 8. 测试补充清单

新增或改造测试时，不要只测 count。必须测试行为。

### 8.1 单元测试

- `Surface.frame` 的 UV 到 3D 映射。
- `BoundaryDef` round-trip。
- line loop 闭合检查。
- arc loop 参数检查。
- `FaceRegion.boundary_id` 与 surface 一致性。
- mount footprint 位于 boundary 内。
- split side panel 后同一个 `Panel` 对应两个 `FaceRegion`，但 panel 仍只有一个。

### 8.2 六棱柱 fixture 测试

必须断言：

- surfaces = 9。
- boundaries = 22。
- panels = 9。
- face_regions = 16。
- side panel 被 z=0 分成 CABIN_A/CABIN_B 两个 FaceRegion。
- partition 生成正反两侧 FaceRegion。
- `check --scope all` 返回 `ok=true`。
- `preview --mode build` 生成非空 `live_preview.glb`。

### 8.3 CATCH 转换测试

必须断言：

- 组件数量与旧数据一致。
- 每个组件有 proxy geometry。
- STEP 路径保留。
- mount 成功/失败都有统计。
- 失败 warning 有候选面和建议修复方式。
- 转换后的 workspace 能 sync/check/preview。

### 8.4 前后端测试

- 后端 API 能调用 CLI 并返回结构化 JSON。
- geometry kernel workspace 默认 GLB path 是 `01_geometry/live_preview.glb`。
- 前端 action 调用 sync/check/preview 接口。
- check findings 能显示在 UI。

## 9. 推荐开发顺序

1. 迁移目录到 `sate_agents/geometry_kernel`，更新 import、测试、prompt 和后端路径。
2. 扩展 `model.py`，加入 `BoundaryDef`、loop、edge、curve、surface frame、panel boundary、face region boundary。
3. 重写 normalize：从模板/请求生成 boundaries 和 face_regions，而不是只复制 requested face。
4. 把 `set_hex_prism_hull()` 从核心层移出，改成模板注册表和 fixture 调用。
5. 补 Boundary/FaceRegion/Panel checks。
6. 重写 preview，从 panel boundary 和 equipment placement 生成 STEP/GLB。
7. 补 CATCH mount 映射和 conversion report。
8. 接后端 API。
9. 接前端几何内核面板。
10. 跑完整验收，修复失败项。

每一步都要留下可运行证据，不要一次性大改到最后才测试。

## 10. 给远程 Codex CLI 的 /goal

建议在远程 Codex CLI 里先输入以下目标，帮助它长期稳定推进：

```text
/goal 在 /data/wqn/open_codex_web 中把 geometry kernel 从当前半成品推进到可验收 MVP：将内核迁移到 ./sate_agents/geometry_kernel 并压平 src 结构；建立 Face/Boundary/FaceRegion 数据模型与校验；删除核心层 set_hex_prism_hull 等算例专用函数，改为模板注册表和 fixture；完成六棱柱边界模型、CATCH 转换、scene sync、check、preview GLB；接通 backend API 和 frontend 几何内核工作区入口。每个阶段必须运行相关测试或 CLI 验证，记录失败原因和修复结果，最终交付非空 01_geometry/live_preview.glb、ok=true 的 checks、可用前端 viewer 链接和完整变更说明。
```

## 11. 给远程 Codex CLI 的开发提示词

可以把下面整段作为远程开发 prompt 使用：

```text
你在 ssh work-server-5090-ali 的 /data/wqn/open_codex_web 仓库中继续开发 geometry kernel。不要重复实现第一版文档中已经完成的 CLI 外壳，要优先修正当前实现没有满足需求的地方。

请先阅读这些材料：
1. 本补充文档：几何数据内核补充开发文档与远程Codex提示词.md
2. 第一版需求文档：几何数据内核新版本开发文档.md
3. 边界设计：geometry_boundary_design.md
4. 六棱柱示例：hex_prism_geometry_example.json

当前关键问题：
1. 核心层出现了 set_hex_prism_hull() 这种算例专用函数，必须移到模板/fixture，不得留在核心 scene_ops。
2. 当前路径 backend/workflow_agents/agents/geometry_kernel/src/geometry_kernel 太深，按要求迁移到仓库根目录 ./sate_agents/geometry_kernel，且 src 下直接放源码文件。
3. 当前模型没有 Boundary，FaceRegion 只有字符串 outer_loop，无法做稳定安装面计算。必须实现 Surface frame、Boundary、Loop、Edge、Curve、Panel.boundary_id、FaceRegion.boundary_id。
4. 当前 preview 只显示 equipment box，不显示 panel、partition、boundary，也不能稳定生成 live_preview.glb。必须重写为从 Panel boundary 和 Equipment placement 生成 STEP/GLB。
5. 当前 CATCH 转换没有生成 MountDef，只把旧 mount 放进 metadata。必须映射到 FaceRegion 或给出具体 conversion warning。
6. 当前还不是前后端完整闭环。必须增加 backend API，并让 frontend geometry kernel 工作区可以运行 sync/check/preview、显示检查结果、打开 live_preview.glb。

开发约束：
- 不要把 hex prism 的数字和 ID 硬编码在核心操作层。hex prism 只能作为模板和测试 fixture。
- 安装、热边界、仿真 selection 都必须引用 FaceRegion.id。
- Boundary 必须在 surface_uv 中表达，vertex 必须有 uv，edge 必须引用 vertex，arc 必须显式 center/radius/direction/sweep_deg。
- Panel 是物理板件，FaceRegion 是功能区域。分舱只生成新的 Boundary/FaceRegion，不要强制切分物理 Panel solid。
- preview 失败时 CLI/API 外层 ok 必须为 false。
- 每完成一个阶段就运行最小测试或 CLI 验证，并更新一个开发进度记录文件，写明通过项、失败项、下一步。

建议执行顺序：
1. 调查当前引用旧 geometry_kernel 路径的文件，列出迁移影响。
2. 迁移到 ./sate_agents/geometry_kernel，修复 import、PYTHONPATH、测试和后端调用路径。
3. 扩展 model 和 scene_io，支持 Boundary/Loop/Edge/Curve 的 JSON round-trip。
4. 基于 hex_prism_geometry_example.json 实现 regular_hex_prism 模板，生成 9 surfaces、22 boundaries、9 panels、16 face_regions。
5. 重写 normalize 和 checks，补 Boundary、FaceRegion、Panel 实体化检查。
6. 重写 preview，从 panel boundary solidize，再叠加 equipment proxy，生成非空 live_preview.glb。
7. 改造 CATCH converter，生成 MountDef 或结构化 warning。
8. 增加 backend geometry-kernel API。
9. 增加 frontend 几何内核面板和 viewer 链接。
10. 跑完整验收，并在最终回复中列出命令、输出文件和未解决风险。

验收必须至少包含：
- python -m geometry_kernel.cli scene sync --workspace-dir <hex_workspace>
- python -m geometry_kernel.cli check --workspace-dir <hex_workspace> --scope all
- python -m geometry_kernel.cli preview --workspace-dir <hex_workspace> --mode build
- live_preview.glb 存在且非空
- hex fixture: surfaces=9, boundaries=22, panels=9, face_regions=16
- CATCH 转换保留组件、proxy geometry、STEP 路径，并处理 mount 映射
- 前端可通过 /viewer?workspaceDir=<workspace>&glbPath=01_geometry/live_preview.glb 查看模型
```

## 12. 下一轮完成标准

下一轮不能只说“实现了基础能力”。必须以文件和命令证明：

```text
<hex_workspace>/00_inputs/geometry_scene.json
<hex_workspace>/01_geometry/geometry_scene.normalized.json
<hex_workspace>/01_geometry/geometry_scene_registry.json
<hex_workspace>/01_geometry/geometry_scene_checks.json
<hex_workspace>/01_geometry/live_preview.glb
<catch_workspace>/00_inputs/geometry_scene.json
<catch_workspace>/01_geometry/conversion_report.json
```

并且：

- `geometry_scene_checks.json.ok == true`，或存在明确允许的 warning 且没有 error。
- `live_preview.glb` 文件大小大于 0。
- 前端 viewer 链接可打开。
- 失败时有结构化错误，不允许静默 fallback。
