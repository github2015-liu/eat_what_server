# Eat What Admin

这是一个本地可运行的后台管理系统，用来查看、修改、删除外卖店铺数据。

## 功能

- 导入 `shops.jsonl`
- 浏览店铺列表
- 查看单店详情
- 修改字段并回写完整 `raw_json`
- 删除记录
- 使用 SQLite 本地存储

## 启动

推荐方式：

- 直接双击 `start.bat`
- 或在 PowerShell 里运行：`powershell -ExecutionPolicy Bypass -File .\start.ps1`
- 也可以手动运行：`python .\server.py`

默认地址：

- http://127.0.0.1:8090

如果服务已经在运行，`start.ps1` 会直接帮你打开后台页面。

## 默认数据来源

如果数据库为空，服务启动时会自动尝试导入：

- `D:\full_stack\capture-eat-data\exports\shops.jsonl`

你也可以在页面里点击“导入 JSONL”手动导入。

## 数据文件

- `server.py`: 后端服务与 SQLite CRUD
- `web/index.html`: 后台页面
- `data/shops.db`: 本地数据库
- `start.ps1`: PowerShell 启动脚本
- `start.bat`: 双击启动脚本
