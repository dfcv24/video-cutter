# Contributing to video-cutter

感谢你对 `video-cutter` 的关注与贡献！无论是修复 Bug、改进场景切分算法、新增存储后端（如 S3 / MinIO / R2），还是完善文档，都非常欢迎。

## 开发环境搭建

1. 确保本机已安装 Python 3.10+、`ffmpeg` 和 [uv](https://docs.astral.sh/uv/)。
2. Fork 并克隆仓库：

```bash
git clone https://github.com/<your-username>/video-cutter.git
cd video-cutter
uv sync --group dev
```

## 开发规范

- 遵循 `pyproject.toml` 中的 Ruff 规则（行宽 100，Python 3.10+ 语法）。
- 所有新增功能或 Bug 修复请补充对应的 `pytest` 测试用例。
- 不要在代码、测试或示例配置中提交任何密钥、私有 Bucket 名称或真实业务地址。

提交 PR 前请确认以下命令全部通过：

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest -v
```

## 提交 Pull Request

1. 基于 `main` 创建特性分支（例如 `feat/s3-storage` 或 `fix/audio-sync`）。
2. 提交信息清晰描述变更原因与影响范围。
3. 在 PR 描述中附上变更说明和本地验证结果。
