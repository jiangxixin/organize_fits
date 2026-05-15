# FITS Header 归档工具

按 FITS header 里的目标名归档文件。默认读取 `OBJECT`，也可以在 GUI 或 CLI 中选择 `AUTO`，依次尝试 `OBJECT`、`OBJNAME`、`TARGNAME`、`TARGET`、`FIELD`、`NAME`。

## Python 环境

本项目默认使用 `/opt/anaconda3/envs/py310/bin/python`，已验证为 Python 3.10。

## 启动 GUI

```bash
./run_gui_py310.sh
```

GUI 默认勾选 `预演 dry-run`，只显示归档计划，不移动或复制文件。确认日志中的目标路径符合预期后，取消勾选再正式运行。

## 打包 macOS App

```bash
./build_app_py310.sh
```

打包结果：

- `dist/FITSHeaderOrganizer.app`
- `dist/FITSHeaderOrganizer.app.zip`

## CLI 用法

```bash
./run_cli_py310.sh /path/to/fits --recursive --dry-run
```

常用参数：

- `--dst /path/to/output`：指定输出目录；默认是源目录下的 `organized`
- `--mode move|copy`：移动或复制；默认 `move`
- `--keyword OBJECT|AUTO|TARGET...`：指定 header 关键字
- `--on-conflict subdir|skip|overwrite|error`：处理同名文件；默认 `subdir`
- `--keep-structure`：在目标名目录下保留原始子目录结构
- `--debug-object`：输出目标名解析细节
