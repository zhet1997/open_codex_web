# Geometry Kernel：Face / Boundary / FaceRegion 设计说明 v0.2

## 1. 设计意图

本设计用于解决卫星舱体建模中的一个核心问题：**安装面必须准确、稳定、可计算，但又不能依赖 CAD BRep 拓扑切割结果**。

因此，本方案把一个可安装区域拆成三层：

```text
Face        = 无限解析几何面，例如 plane / cylinder
Boundary    = Face 的有限边界，在 Face 的局部 UV 坐标中定义
FaceRegion  = Face + Boundary + 语义属性，是真正用于安装计算的工程对象
```

其中，设备安装、投影、footprint 判断、舱室归属、热边界、结构连接等操作都不直接绑定 CAD face，而是绑定稳定的 `FaceRegion.id`。

---

## 2. 为什么不能只写 `vertices: ["A", "B", "C", "D", "A"]`

`["A", "B", "C", "D", "A"]` 只是一串拓扑引用，表示闭合顺序，不包含坐标。

工程上必须显式拆成：

```text
Vertex：有坐标，通常是 UV 坐标
Edge：连接两个 Vertex，并定义边的曲线类型
Loop：按顺序引用 Vertex / Edge，形成闭合边界
```

所以正确结构是：

```json
{
  "vertices": {
    "A": { "uv": [0, 0] },
    "B": { "uv": [1000, 0] },
    "C": { "uv": [1000, 500] },
    "D": { "uv": [0, 500] }
  },
  "edges": [
    { "id": "E_AB", "from": "A", "to": "B", "curve": { "type": "line" } },
    { "id": "E_BC", "from": "B", "to": "C", "curve": { "type": "line" } },
    { "id": "E_CD", "from": "C", "to": "D", "curve": { "type": "line" } },
    { "id": "E_DA", "from": "D", "to": "A", "curve": { "type": "line" } }
  ],
  "loop": ["A", "B", "C", "D", "A"]
}
```

这种分层与 CAD/mesh/拓扑系统中的基本思想一致：几何点、边曲线和闭合环是分开的。这样后续做分割、安装引用、边界检查时不会因为坐标重复或拓扑重建导致 ID 不稳定。

---

## 3. Face：无限解析面

`Face` 只定义数学曲面，不定义可安装范围。

首版建议支持：

```text
plane
cylinder
```

平面示例：

```json
{
  "id": "SURF_SIDE_00",
  "type": "plane",
  "frame": {
    "origin_3d": [1000, 0, 0],
    "u_axis_3d": [-0.5, 0.866025, 0],
    "v_axis_3d": [0, 0, 1],
    "normal_axis_3d": [0.866025, 0.5, 0]
  }
}
```

含义：

```text
P(u, v) = origin_3d + u * u_axis_3d + v * v_axis_3d
```

`normal_axis_3d` 用于定义正法向侧。外壳板一般让 `normal_axis_3d` 指向舱体外侧，这样内侧安装面通常是 `surface_side = "-N"`。

---

## 4. Boundary：UV 空间中的闭合边界

`Boundary` 必须挂在某个 `surface_id` 上，并在该 surface 的局部 UV 坐标系中表达。

推荐结构：

```json
{
  "id": "B_SIDE_00_CABIN_A",
  "surface_id": "SURF_SIDE_00",
  "coordinate_space": "surface_uv",
  "outer_loop": {
    "vertices": {
      "A": { "uv": [0, -500] },
      "B": { "uv": [1000, -500] },
      "C": { "uv": [1000, 0] },
      "D": { "uv": [0, 0] }
    },
    "edges": [
      { "id": "E_AB", "from": "A", "to": "B", "curve": { "type": "line" } },
      { "id": "E_BC", "from": "B", "to": "C", "curve": { "type": "line" } },
      { "id": "E_CD", "from": "C", "to": "D", "curve": { "type": "line" } },
      { "id": "E_DA", "from": "D", "to": "A", "curve": { "type": "line" } }
    ],
    "winding": "ccw"
  },
  "inner_loops": []
}
```

### 4.1 直线边

直线边只需要端点：

```json
{ "type": "line" }
```

计算公式：

```text
P(t) = (1 - t) * P0 + t * P1,  t in [0, 1]
```

### 4.2 圆弧边

圆弧边除了端点，还需要圆心、半径和方向。为了避免“大小圆弧”歧义，建议显式记录 `sweep_deg`。

```json
{
  "type": "arc",
  "center_uv": [500, 0],
  "radius_mm": 100,
  "direction": "ccw",
  "sweep_deg": 180
}
```

完整圆不建议用“同一个起点和终点的一条 arc”表达。首版推荐拆成两段 180° 圆弧：

```text
A -> B: 180° arc
B -> A: 180° arc
```

这样更容易校验，也更容易转成 CAD wire。

---

## 5. FaceRegion：真正的安装面

`FaceRegion` 是最终用于安装计算的对象。

它必须包含：

```text
face/surface 引用
boundary 引用
所属 panel
所属 cabin
所在 surface 的哪一侧
是否可安装
稳定 ID / alias
```

示例：

```json
{
  "id": "FR_CABIN_A_SIDE_00_INNER",
  "surface_id": "SURF_SIDE_00",
  "panel_id": "PANEL_SIDE_00",
  "boundary_id": "B_SIDE_00_CABIN_A",
  "cabin_id": "CABIN_A",
  "surface_side": "-N",
  "side_role": "inner",
  "mountable": true
}
```

安装关系必须引用 `face_region_id`，而不是引用 `surface_id` 或 CAD face index。

---

## 6. 分舱与面分割

面分割的本质是：

```text
不改 Face
不改 Surface
只生成新的 Boundary / FaceRegion
```

以六棱柱沿轴向中点 `z = 0` 分舱为例：

```text
原始侧板：v ∈ [-500, 500]
CABIN_A 侧板区域：v ∈ [-500, 0]
CABIN_B 侧板区域：v ∈ [0, 500]
```

因此同一块物理侧板仍然是一个 `Panel`，但它在两个舱内暴露出两个 `FaceRegion`。

---

## 7. 物理 Panel 与 FaceRegion 的关系

需要区分两个概念：

```text
Panel       = 物理板件，用于厚度实体化、材料、质量、结构
FaceRegion  = 板件上的可安装/可仿真区域，用于安装、热边界、舱室归属
```

一个 Panel 可以对应多个 FaceRegion。

例如六棱柱侧板：

```text
PANEL_SIDE_00 是一块完整物理板，范围 z=-500 到 z=+500
FR_CABIN_A_SIDE_00_INNER 是该板在 CABIN_A 中的内侧区域
FR_CABIN_B_SIDE_00_INNER 是该板在 CABIN_B 中的内侧区域
```

这种设计可以避免为了分舱而把物理板件错误切成多个 CAD 实体。

---

## 8. 六棱柱卫星示例的对象数量

算例设定：

```text
正六棱柱外壳
六边形边长：1000 mm
轴线方向：Z
轴线长度：1000 mm
内部分隔板：z = 0，法向与轴线一致，即 normal = +Z
```

外壳物理板件：

```text
6 个侧板 + 2 个端板 = 8 个 shell panels
```

加入中间隔板后：

```text
物理板件总数 = 8 个 shell panels + 1 个 partition panel = 9
```

外壳被分舱后形成的舱内外壳区域：

```text
6 个侧板 × 2 个舱 = 12
2 个端板 × 1 个舱 = 2
合计 = 14 个 shell FaceRegions
```

如果隔板两侧也可安装，则额外生成：

```text
partition negative side = CABIN_A
partition positive side = CABIN_B
额外 2 个 partition FaceRegions
```

所以：

```text
仅统计外壳舱内区域：14
包含隔板两侧安装区域：16
```

---

## 9. 加厚实体化设计

厚度属于 `Panel`，不属于 `FaceRegion`。

原因是：

```text
Panel 是物理板件
FaceRegion 是板件上的功能区域
```

推荐结构：

```json
{
  "id": "PANEL_SIDE_00",
  "surface_id": "SURF_SIDE_00",
  "boundary_id": "B_SIDE_00_FULL",
  "thickness": {
    "value_mm": 12,
    "mode": "symmetric"
  },
  "solidization": {
    "method": "surface_uv_loop_extrusion",
    "scope": "panel"
  }
}
```

### 9.1 平面板实体化

对于 plane panel：

```text
1. 读取 Panel.boundary_id
2. 在 surface_uv 中生成闭合 wire
3. 映射为 3D bounded face
4. 按 surface normal 加厚
```

`symmetric` 模式：

```text
-N 方向 t/2
+N 方向 t/2
```

`outward` / `inward` 可通过 `surface_side` 或 panel normal policy 显式定义。

### 9.2 圆柱板实体化

对于 cylinder panel：

```text
1. Boundary 仍使用 cylinder 的 UV 坐标
2. u 通常表示 theta_deg 或 arc length
3. v 表示 axis coordinate
4. 厚度通过半径偏置生成
```

首版建议只稳定支持完整圆筒或 theta-z 矩形圆柱段。任意曲线圆柱面片可以后续扩展。

### 9.3 不推荐的路径

首版不建议使用：

```text
全局 shell offset
任意 BRep MakeThickSolid
导入 STEP 后自动按 CAD face 加厚
```

推荐采用：

```text
per-panel independent solidization
```

即每块物理 panel 独立实体化，分舱产生的 FaceRegion 不强制生成独立实体。

---

## 10. 校验要求

Boundary 校验：

```text
vertices 必须有 uv 坐标
edge.from / edge.to 必须存在
loop 必须闭合
line 边不得退化
arc 边端点必须落在同一圆上
arc.sweep_deg 必须与 direction 一致
outer_loop 不得自交
inner_loops 必须位于 outer_loop 内
```

FaceRegion 校验：

```text
surface_id 存在
panel_id 存在
boundary_id 存在且属于同一 surface
cabin_id 存在
surface_side 只能为 +N 或 -N
mountable 为 boolean
```

Panel 实体化校验：

```text
thickness.value_mm > 0
boundary 可生成有效 wire
plane panel 生成体积 > 0
cylinder panel 半径偏置合法
```

---

## 11. 设计总结

本方案的核心思想是：

```text
Face 是几何载体
Boundary 是有限约束
Panel 是物理板件
FaceRegion 是工程安装单元
```

这样可以同时满足：

```text
几何稳定
安装准确
分舱可追溯
实体化可控
不依赖 CAD 拓扑命名
```
