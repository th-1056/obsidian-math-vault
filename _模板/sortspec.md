---
sorting-spec: |
  target-folder: /*
  /folders
    < a-z
  /:files
    < a-z by-metadata: order

  target-folder: _问题本
  /:files
    > a-z
---

文件浏览器排序规则（由 Custom File Explorer sorting 插件读取，请勿删除）：
- 文件夹按名称自然排序（1.2 在 1.10 之前）；
- 条目按属性 `order`（在所在文件夹内的先后顺序）排序；
- 小节下的“作业”子文件夹由样式表固定在最下方；
- `_问题本` 里的记录按文件名倒序（最新的在最上面）。
