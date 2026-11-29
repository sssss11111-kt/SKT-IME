# 上游源码与仓库边界

GitHub 仓库保存 SKT-IME 自有代码、平台补丁、文档、测试和构建脚本。

`work/` 是本地上游源码和构建目录，包含 librime、Weasel、Squirrel 的浅克隆、子模块和生成产物，体积较大，不直接提交到仓库。Windows 或 macOS 协作者执行下面的命令即可恢复相同上游源码并重新应用 SKT-IME 修改：

```bash
./scripts/bootstrap-upstream.sh
```

平台修改以 `platform/patches/weasel.patch` 和
`platform/patches/squirrel.patch` 保存。上游许可证文件随各自上游仓库恢复。
