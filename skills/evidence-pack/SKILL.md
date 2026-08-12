---
name: evidence-pack
description: 证据打包(坐标+图斑ID+属性快照+可选渲染图)。渲染失败降级为坐标+属性文本证据, 证据包永远生成。
version: 0.1.0
license: Apache-2.0
input: subject_type, subject_id, geom, render_options, trace_id
output: evidence bundle {coords, feature_id, attrs, render_failed, uri, trace_id}
failure: 渲染失败 -> 标记 render_failed:true, 降级为文本证据
---
