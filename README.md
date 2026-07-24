# WeChat Hide（macOS）

摄像头检测到**只有本人**时微信可用；检测到**其他人脸**时自动隐藏微信。

> 当前版本仅支持 **macOS**（本机已检测到 `/Applications/WeChat.app`）。

## 安装

```bash
cd wechat-hide
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m wechat_hide download-models
python -m wechat_hide doctor
```

## 使用（双击启动）

请双击下面任一文件（**不要**再点旧的空白窗口相关方式）：

1. **`启动 WeChat Hide.command`**（最稳）  
2. 或 **`打开WeChatHide.app`**

会打开终端并弹出独立窗口；**关闭窗口即退出**。

若仍无窗口：看终端里的报错，或打开 `data/app.log`。

摄像头权限请给「终端」勾选。

## 权限

1. **摄像头**：系统设置 → 隐私与安全性 → 摄像头 → 允许「终端」或 Cursor/Python  
2. **辅助功能**：系统设置 → 隐私与安全性 → 辅助功能 → 允许终端/Python（用于隐藏微信）  
3. 若弹出「要控制 System Events / 微信吗」→ 点允许

## 策略

| 画面 | 行为 |
|------|------|
| 仅本人 | 显示微信 |
| ≥2 张脸 | 隐藏微信 |
| 仅陌生人 | 隐藏微信 |
| 无人脸约 8 秒 | 隐藏微信 |
